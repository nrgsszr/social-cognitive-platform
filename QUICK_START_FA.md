# شروع سریع نسخهٔ شناختی

ماژول جدید در `src/modules/cognition` است. راهنمای کامل با توضیح فایل‌ها، نمودار جریان، چرخهٔ هدف، مرز مسئولیت‌ها و ارزیابی در [docs/COGNITIVE_GUIDE_FA.md](docs/COGNITIVE_GUIDE_FA.md) قرار دارد.

پایتون ۳٫۱۲ پیشنهاد می‌شود. در پوشهٔ پروژه:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe run_social_simulation.py --config configs/social_cognitive_fixed.yaml
.\.venv\Scripts\python.exe run_social_simulation.py --config configs/social_cognitive_dynamic.yaml
.\.venv\Scripts\python.exe -m pytest -q
```

در YAML، `topic` موضوع مشترک را مشخص می‌کند؛ `cognitive_initial_states` شرایط هر عامل، `cognitive_goals` بودجهٔ گام اهداف و `cognitive_architecture.mode` حالت ثابت یا متغیر را تعیین می‌کند. هدف اولیهٔ صریح لازم نیست.

برای مقایسهٔ معماری‌ها و بررسی ورودی‌های یکسان:

```powershell
.\.venv\Scripts\python.exe run_cognitive_comparison.py --output runs/comparison_01
.\.venv\Scripts\python.exe run_cognitive_probes.py --output runs/probes_01
```

پوشهٔ خروجی باید برای مقایسه و پروب جدید باشد؛ این فرمان‌ها خروجی قبلی را بازنویسی نمی‌کنند. مثال انقضای هدف: `configs/social_cognitive_blocked.yaml`.

نمونهٔ نتایج آزموده‌شده در `examples/verified_outputs` قرار دارد. این نسخه بدون API و با مؤلفه‌های قاعده‌محور اجرا می‌شود؛ اجرای واقعی مدل زبانی یا OASIS ادعا نشده است.
