"""Opt-in local inference (Ollama), sharing Foundry's OS lock; never downloads.

Model adları kodda sabit değildir: `studio/pipeline/local-models.json` kataloğundan
çözülür. Düşünen (thinking) modellerde `think` kapatılır; içerik yine boş dönerse
`/no_think` ile tek sınırlı yeniden deneme yapılır, sonra fail-closed hata verilir.
"""
import ctypes
import json
import os
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from .llm_executor import ModelError

MODEL = 'qwen2.5-coder:1.5b'   # yalnız katalog yoksa kullanılan geriye dönük varsayılan
BASE = 'http://127.0.0.1:11434/v1'
LOCK = Path(os.environ.get('USERPROFILE', 'C:/Users/esmak')) / 'Downloads/harun-ai-foundry/harun-ai-foundry/data/operations/local-inference.lock'
CONTEXT_CHAR_LIMIT = 12000
DEFAULT_RAM_MB = 2048


def memory_available():
    class Memory(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(name, ctypes.c_ulonglong) for name in ('total','available','total_page','available_page','total_virtual','available_virtual','extended')]
    state=Memory();state.length=ctypes.sizeof(state)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
        return 0
    return state.available


@contextmanager
def inference_lock():
    import msvcrt
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with LOCK.open('a+b') as handle:
        if handle.seek(0, 2) == 0:handle.write(b'0');handle.flush()
        handle.seek(0)
        acquired=False
        try:
            try:msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1);acquired=True
            except OSError:pass
            yield acquired
        finally:
            if acquired:
                handle.seek(0);msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ModelError('Yerel model yönlendirmesi reddedildi')


def request(endpoint, body=None, timeout=5):
    if endpoint not in ('tags', 'generate'):raise ModelError('Geçersiz yerel işlem')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    query=urllib.request.Request('http://127.0.0.1:11434/api/'+endpoint,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json'})
    try:
        with opener.open(query, timeout=timeout) as response:
            raw=response.read(65537)
        if len(raw)>65536:raise ModelError('Yerel yanıt boyut sınırı')
        return json.loads(raw)
    except ModelError:raise
    except Exception as exc:raise ModelError('Yerel model erişimi: '+type(exc).__name__) from exc


def catalog_entry(model_id):
    """Katalogdan model kaydı; katalog yoksa geriye dönük varsayılan kayıt."""
    try:
        from .model_registry import local_models
    except Exception:  # noqa: BLE001 - katalog modülü yoksa eski davranış
        local_models = None
    rows = local_models() if local_models else []
    for row in rows:
        if row.id == model_id:
            return row
    if not rows and model_id == MODEL:
        class _Fallback:
            id = MODEL
            transport = 'ollama-http'
            context = 8192
            max_output = 1024
            ram_mb = DEFAULT_RAM_MB
            thinking = False
        return _Fallback()
    return None


def _answer(result):
    """Yanıtı doğrular; boş/kesik çıktı başarı sayılmaz."""
    answer = result.get('response')
    if not isinstance(answer, str) or not answer.strip():
        raise ModelError('MODEL_EMPTY_CONTENT: Yerel model boş içerik döndürdü')
    if result.get('done') is not True:
        raise ModelError('Yerel model yanıtı tamamlanmadı')
    if result.get('done_reason') == 'length':
        raise ModelError('Yerel model çıktısı tamamlanmadı (token sınırı)')
    return answer


def _wait_for_ram(required_bytes, timeout_s=None, step_s=2):
    """``keep_alive=0`` ile model boşalırken kısa süre bekler; olmazsa False.

    Guard gevşetilmez: RAM yeterli hale gelmezse çağıran hata verir. Bekleme
    süresi ``AHOS_LOCAL_RAM_WAIT_S`` ile ayarlanır (testlerde 0).
    """
    import time as _time

    if timeout_s is None:
        try:
            timeout_s = float(os.environ.get('AHOS_LOCAL_RAM_WAIT_S', '30'))
        except ValueError:
            timeout_s = 30.0
    deadline = _time.monotonic() + max(0.0, timeout_s)
    while True:
        if memory_available() >= required_bytes:
            return True
        if _time.monotonic() >= deadline:
            return False
        _time.sleep(step_s)


def transport(system, prompt, settings):
    if settings.base_url.rstrip('/') != BASE:
        raise ModelError('Bu yerel işçi yalnız sabit localhost Ollama ucunu kullanır')
    spec = catalog_entry(settings.model)
    if spec is None:
        raise ModelError('Yerel model katalogda yok; seçim model_registry.choose_local ile yapılmalı')
    if len(system) + len(prompt) > CONTEXT_CHAR_LIMIT:
        raise ModelError('Yerel bağlam sınırı; görev bölünmeli')
    with inference_lock() as acquired:
        if not acquired:
            raise ModelError('Yerel model başka görevde; tekrar denemek için bekle')
        required = max(int(spec.ram_mb), DEFAULT_RAM_MB) * 1024 * 1024
        if memory_available() < required and not _wait_for_ram(required):
            raise ModelError(f'Bu model için en az {required // 1024 ** 3} GiB kullanılabilir RAM gerekli')
        tags = request('tags')
        if not any(row.get('name') == spec.id for row in tags.get('models', [])):
            raise ModelError('Yerel model kurulu değil; otomatik indirme yapılmadı')
        # Çağıranın token bütçesi katalog tavanıyla sınırlanır (belge işçisi 700 ister).
        requested = int(getattr(settings, 'max_tokens', 0) or 0)
        num_predict = min(requested, int(spec.max_output or 1024)) if requested > 0 else int(spec.max_output or 1024)
        body = dict(model=spec.id, system=system, prompt=prompt, stream=False,
                    keep_alive=0, options=dict(num_ctx=4096, num_predict=num_predict, temperature=0))
        # Şema işçileri JSON ister; belge/metin işçileri düz metin ister.
        if getattr(settings, 'response_format', 'json') == 'json':
            body['format'] = 'json'
        else:
            # Ölçülen sorun: 1.5B metin modunda istemi yankılayıp token sınırına kadar
            # tekrar ediyordu (LOCAL-SMOKE-002: done_reason=length). Bounded düzeltme:
            # düşük tekrar cezası + istem yankısında durma dizileri.
            body['options']['repeat_penalty'] = 1.1
            body['options']['repeat_last_n'] = 256
            body['stop'] = ['\nKullanıcı:', '\n\nKullanıcı:', '\nAsistan:']
        if getattr(spec, 'thinking', False):
            body['think'] = False
        result = request('generate', body, timeout=min(settings.timeout_seconds, 180))
        try:
            return _answer(result)
        except ModelError as first:
            thinking = result.get('thinking') or ''
            if thinking or getattr(spec, 'thinking', False):
                # Düşünen model bütçeyi düşünmeye harcamış olabilir: tek sınırlı yeniden deneme.
                body['prompt'] = prompt + ' /no_think'
                body['options']['num_predict'] = min(num_predict * 2, 2048)
                body['think'] = False
            elif 'token sınırı' in str(first) and (result.get('response') or '').strip():
                # Metin üretimi kesildi: kısa tutma talimatı + daha geniş bütçe ile tek deneme.
                body['prompt'] = prompt + '\n\nYanıtı kısa tut: en fazla 200 kelime.'
                body['options']['num_predict'] = min(max(num_predict * 2, 1024),
                                                    int(spec.max_output or 1024) * 2)
            else:
                raise
            retry = request('generate', body, timeout=min(settings.timeout_seconds, 180))
            try:
                return _answer(retry)
            except ModelError as second:
                raise ModelError(f'{second} (tek onarım denemesi de başarısız)') from first


# ------------------------------------------------------- çıktı doğrulama katmanı
# Benchmark'ta kanıtlanan üç zayıflık (markdown çiti, JSON şeması, kelime sınırı)
# burada ölçülür. Doğrulanmayan çıktı başarı sayılmaz; modelin kapasite eksiği
# sahte başarıyla örtülmez — yeniden deneme sonrası yine olmuyorsa hata verilir.

import re  # noqa: E402 - dosya başında değil, katmanla birlikte okunur

FENCE = re.compile(r'^\s*```[A-Za-z0-9_+-]*\s*\n?(.*?)\n?\s*```\s*$', re.S)


def sanitize_output(text):
    """Markdown kod çitini ve baştaki/sondaki boşluğu temizler; içerik uydurmaz."""
    value = (text or '').strip()
    match = FENCE.match(value)
    if match:
        value = match.group(1).strip()
    return value


def first_json_object(text):
    """Metindeki ilk dengeli ``{...}`` bloğunu döndürür (yoksa ``None``)."""
    start = text.find('{')
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == '\\':
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return None


def parse_json_output(text):
    """Çiti temizleyip JSON'u ayrıştırır; olmazsa ``None`` (uydurma yok)."""
    cleaned = sanitize_output(text)
    for candidate in (cleaned, first_json_object(cleaned)):
        if not candidate:
            continue
        try:
            return json.loads(candidate)
        except ValueError:
            continue
    return None


def complete_json(system, prompt, settings, validator=None, *, retries=1):
    """JSON üretir, şemayı doğrular, gerekirse bir kez düzeltme ister.

    ``validator(data) -> (ok: bool, reason: str)``. Doğrulanamazsa ``ModelError``;
    boş yanıt veya uydurulmuş alan döndürülmez.
    """
    attempts = max(1, int(retries) + 1)
    last = None
    for attempt in range(attempts):
        active_prompt = prompt if attempt == 0 else (
            prompt + '\n\nÖNEMLİ: yalnızca geçerli JSON döndür. Açıklama ve markdown çiti yok.'
        )
        raw = transport(system, active_prompt, settings)
        data = parse_json_output(raw)
        if data is None:
            last = ModelError('JSON_PARSE_FAILED: model geçerli JSON üretmedi')
            continue
        if validator is not None:
            ok, reason = validator(data)
            if not ok:
                last = ModelError(f'SCHEMA_MISMATCH: {reason}')
                continue
        return data
    raise last or ModelError('JSON üretilemedi')


def validate_code(text, entry=None, params=None):
    """Kodu derler ve AST ile **tam** fonksiyon adı/imza eşleşmesi doğrular.

    ``entry`` verilirse ad birebir eşleşmeli (``def add`` ≠ ``def add_numbers``),
    ``params`` verilirse zorunlu parametre sayısı da eşleşmeli. Kod çalıştırılmaz.
    """
    import ast

    code = sanitize_output(text)
    try:
        compile(code, '<model>', 'exec')
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ModelError(f'CODE_SYNTAX_ERROR: {exc.msg} (satır {exc.lineno})') from exc
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    if entry:
        node = functions.get(entry)
        if node is None:
            raise ModelError(f'CODE_MISSING_ENTRY: {entry} tanımı yok '
                             f'(bulunan: {sorted(functions) or "yok"})')
        if params is not None:
            positional = len(node.args.args) + len(node.args.posonlyargs)
            if positional < int(params):
                raise ModelError(f'CODE_SIGNATURE_MISMATCH: {entry} en az {params} parametre almalı '
                                 f'(gelen: {positional})')
    elif not functions:
        raise ModelError('CODE_NO_FUNCTION: hiç fonksiyon tanımı yok')
    return code


def complete_code(system, prompt, settings, entry=None, *, retries=1):
    """Kod üretir; çit temizlenir, derlenir, giriş fonksiyonu aranır. Olmazsa hata."""
    attempts = max(1, int(retries) + 1)
    last = None
    for attempt in range(attempts):
        active_prompt = prompt if attempt == 0 else (
            prompt + '\n\nÖNEMLİ: yalnızca ham Python kodu yaz. Markdown çiti ve açıklama yok.'
        )
        raw = transport(system, active_prompt, settings)
        try:
            return validate_code(raw, entry)
        except ModelError as exc:
            last = exc
    raise last or ModelError('Kod üretilemedi')


def task_contract(name: str, path=None) -> dict:
    """`studio/pipeline/task-contracts.json` içinden görev sözleşmesi okur.

    Sözleşme; görev türü, istem/onarım metni, fonksiyon adı-imzası ve probe
    beklentisini taşır. Dosya yoksa boş sözlük döner (uydurma sözleşme yok).
    """
    if path or os.environ.get("AHOS_TASK_CONTRACTS_JSON"):
        target = Path(path or os.environ["AHOS_TASK_CONTRACTS_JSON"])
    else:
        try:
            from .model_registry import DEFAULT_LOCAL_MODELS as _catalog
            target = _catalog.parent / "task-contracts.json"
        except Exception:  # noqa: BLE001 - katalog modülü yoksa yol çözülemez
            return {}
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    contract = (raw.get("contracts") or {}).get(name)
    return dict(contract) if isinstance(contract, dict) else {}


def validate_word_count(text, target, tolerance=2):
    """Kelime sayısı hedefin ±tolerans içinde mi (Türkçe metin)."""
    words = [w for w in re.split(r'\s+', (text or '').strip()) if w]
    return abs(len(words) - int(target)) <= int(tolerance), f'{len(words)} kelime (hedef {target}±{tolerance})'


def _attempt_settings(settings, fallbacks):
    """Birincil ayar + yedek ayarlar zinciri (yinelenen model atlanır)."""
    chain = [settings]
    for item in fallbacks or ():
        if item is not None and all(item.model != row.model for row in chain):
            chain.append(item)
    return chain


def complete_text(system, prompt, settings, validator=None, *, repair_prompt=None,
                  retries=1, fallbacks=()):
    """Metin üretir; doğrulama başarısızsa tek onarım, sonra yedek model dener.

    ``validator(text) -> (ok, reason)``. Hiçbir model doğrulanmış çıktı veremezse
    ``ModelError`` yükselir; uydurma/kesilmiş çıktı başarı sayılmaz.
    """
    attempts = max(1, int(retries) + 1)
    last = None
    for active in _attempt_settings(settings, fallbacks):
        for attempt in range(attempts):
            if attempt == 0:
                active_prompt = prompt
            else:
                active_prompt = repair_prompt or (
                    prompt + '\n\nDİKKAT: Önceki yanıt kurala uymadı. Kurala tam uy.'
                )
            try:
                text = sanitize_output(transport(system, active_prompt, active))
            except ModelError as exc:
                last = exc
                break                      # bu modelin kalan denemelerini atla
            if validator is None:
                return text
            ok, reason = validator(text)
            if ok:
                return text
            last = ModelError(f'VALIDATION_FAILED[{active.model}]: {reason}')
    raise last or ModelError('Metin üretilemedi')
