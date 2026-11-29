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
        if memory_available() < required:
            raise ModelError(f'Bu model için en az {required // 1024 ** 3} GiB kullanılabilir RAM gerekli')
        tags = request('tags')
        if not any(row.get('name') == spec.id for row in tags.get('models', [])):
            raise ModelError('Yerel model kurulu değil; otomatik indirme yapılmadı')
        num_predict = int(spec.max_output or 1024)
        body = dict(model=spec.id, system=system, prompt=prompt, format='json', stream=False,
                    keep_alive=0, options=dict(num_ctx=4096, num_predict=num_predict, temperature=0))
        if getattr(spec, 'thinking', False):
            body['think'] = False
        result = request('generate', body, timeout=min(settings.timeout_seconds, 180))
        try:
            return _answer(result)
        except ModelError as first:
            thinking = result.get('thinking') or ''
            if not (thinking or getattr(spec, 'thinking', False)):
                raise
            # Düşünen model bütçeyi düşünmeye harcamış olabilir: tek sınırlı yeniden deneme.
            body['prompt'] = prompt + ' /no_think'
            body['options']['num_predict'] = min(num_predict * 2, 2048)
            body['think'] = False
            retry = request('generate', body, timeout=min(settings.timeout_seconds, 180))
            try:
                return _answer(retry)
            except ModelError as second:
                raise ModelError(f'{second} (thinking bütçeyi tüketti; /no_think denendi)') from first
