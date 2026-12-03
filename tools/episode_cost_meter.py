"""URE-04: Bölüm başına gerçek maliyet ölçümü (≤ 1 EUR hedef).

Her aşamanın fiili harcamasını kayıt altına alır; bölüm bitince özet rapor
üretir ve bütçe tavanını kontrol eder (fail-closed).

Kayıt dosyası: <episode_dir>/cost_ledger.jsonl
Rapor dosyası: <episode_dir>/cost_report.json

Kullanım:
    meter = EpisodeCostMeter(episode_dir)
    meter.record("voice", provider="local-edge", units=12.5, cost_eur=0.0)
    report = meter.finalize()
    # report["within_budget"] == True
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

EPISODE_BUDGET_EUR = 1.0  # URE-04 hedefi


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class EpisodeCostMeter:
    """Bölüm maliyet sayacı; JSONL defteri tutar."""

    def __init__(self, episode_dir: str | Path) -> None:
        self.episode_dir = Path(episode_dir)
        self.episode_dir.mkdir(parents=True, exist_ok=True)
        self._ledger_path = self.episode_dir / "cost_ledger.jsonl"
        self._report_path = self.episode_dir / "cost_report.json"
        self._entries: list[dict] = self._load_existing()

    def _load_existing(self) -> list[dict]:
        if not self._ledger_path.exists():
            return []
        entries = []
        for line in self._ledger_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return entries

    def record(
        self,
        stage: str,
        *,
        provider: str = "local",
        units: float = 0.0,
        cost_eur: float = 0.0,
        note: str = "",
    ) -> dict:
        """Bir aşamanın gerçek maliyetini kaydet."""
        if cost_eur < 0:
            raise ValueError("cost_eur negatif olamaz")
        entry = {
            "ts": _utc(),
            "stage": stage,
            "provider": provider,
            "units": round(float(units), 4),
            "cost_eur": round(float(cost_eur), 6),
            "note": note,
        }
        self._entries.append(entry)
        with self._ledger_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def total_cost_eur(self) -> float:
        return round(sum(e["cost_eur"] for e in self._entries), 6)

    def within_budget(self) -> bool:
        return self.total_cost_eur() <= EPISODE_BUDGET_EUR

    def by_stage(self) -> dict[str, float]:
        stages: dict[str, float] = {}
        for e in self._entries:
            stages[e["stage"]] = round(stages.get(e["stage"], 0.0) + e["cost_eur"], 6)
        return stages

    def finalize(self) -> dict:
        """Bölüm tamamlandı: özet rapor üret ve diske yaz."""
        total = self.total_cost_eur()
        ok = total <= EPISODE_BUDGET_EUR
        report = {
            "schema": "ahos.episode_cost.v1",
            "finalized_at": _utc(),
            "total_cost_eur": total,
            "budget_eur": EPISODE_BUDGET_EUR,
            "within_budget": ok,
            "verdict": "GECTI" if ok else "BUTCE_ASIMI",
            "by_stage": self.by_stage(),
            "entry_count": len(self._entries),
        }
        self._report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return report

    def reset(self) -> None:
        """Defterleri sıfırla (test amaçlı)."""
        self._entries = []
        if self._ledger_path.exists():
            self._ledger_path.unlink()
        if self._report_path.exists():
            self._report_path.unlink()
