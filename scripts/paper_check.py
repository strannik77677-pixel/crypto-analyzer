"""Сверка paper trading с бэктестом за тот же период. Расхождение = проблема исполнения или ошибка в модели.
python scripts/paper_check.py"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pandas as pd
from src.paper.reconcile import load_dailies, compare


def main():
    eq = pd.read_csv(ROOT / "paper" / "equity.csv", parse_dates=["date"])
    if len(eq) < 2:
        print("Мало данных: нужно минимум 2 дня paper trading.")
        return
    m = compare(eq, load_dailies())
    print(m[["date", "value", "backtest", "diff_pct"]].round(2).to_string(index=False))
    worst = m["diff_pct"].abs().max()
    print(f"\nМакс. расхождение: {worst:.2f}%  " + ("OK" if worst < 2 else "ПРОВЕРИТЬ: расхождение > 2%"))


if __name__ == "__main__":
    main()
