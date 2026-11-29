"""Пересобрать dashboard.html.  python scripts/build_dashboard.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.dashboard import build

if __name__ == "__main__":
    print("Дашборд:", build())
