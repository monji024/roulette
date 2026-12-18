<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/lang-English-1f6feb?style=flat-square" alt="English"></a>
  <a href="fa.md"><img src="https://img.shields.io/badge/lang-فارسی-2ea043?style=flat-square" alt="فارسی"></a>
</p>

<h1 align="center">ROULETTE</h1>

<p align="center">
  <strong>شیش تا خونه، یه راستش. برگشت نداره.</strong>
</p>

<p align="center">
  <a href="https://github.com/monji024/roulette/stargazers"><img src="https://img.shields.io/github/stars/monji024/roulette?style=for-the-badge&logo=github" alt="Stars"></a>
  <a href="https://github.com/monji024/roulette/network/members"><img src="https://img.shields.io/github/forks/monji024/roulette?style=for-the-badge&logo=github" alt="Forks"></a>
  <a href="https://github.com/monji024/roulette/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-informational?style=for-the-badge" alt="License"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Ruby-اختیاری-CC342D?style=flat-square&logo=ruby&logoColor=white" alt="Ruby">
  <img src="https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey?style=flat-square" alt="Platform">
  <img src="https://img.shields.io/badge/بازیکن-۲-red?style=flat-square" alt="Players">
</p>

<p align="center">
  <img src="media/r.gif" alt="Roulette" width="480">
</p>

<p align="center">
  <strong>شیش گوله، شیش شانس</strong><br>
  ترسو نباش، این بازی یه سر برده یا مرگ یا زندگی<br>
  حس میکنی خیلی شجاعی؟ بیا بازی کنیم
</p>

<p align="center">
  اگه خوشت اومد یه <strong>⭐ استار</strong> بزن<br>
  اگه میخوای روش کار کنی هم <strong>فورک</strong>ش کن
</p>

---

## این چیه اصلا

**ROULETTE** یه بازی ترمینالیه که فقط و فقط **دو نفره** بازی می‌شه.

دو نفر یه اسلحه‌ی مشترک دارن، یه اتصال زنده‌ی TCP، و تو هر نوبت یه سؤال تکراری:

> دفعه‌ی بعد همونیه؟

کل موتور بازی (منطق، شبکه و رابط کاربری) با **پایتون** نوشته شده.  
یه لایه‌ی روایت جدا هم با **روبی** کنارش هست که حال و هوای بازی رو می‌سازه.

روبی اختیاریه — بدونش هم بازی درست کار می‌کنه، فقط ساده‌تر می‌شه.

---

## ⚠ قوانین بازی

با اجرا کردن بازی و وارد شدن به یه میز، این قوانین رو قبول کردی:

۱. **با ورود به بازی یعنی قوانین رو پذیرفتی**  
   این هشدار فقط یه بار نشونت داده می‌شه. صفحه‌ی قوانین فقط یه بار، قبل از هاست یا جوین کردن، میاد و همین تنها اخطاریه.

۲. **حق اجرای بازی روی ماشین‌های مجازی رو نداری**  
   این بازی برای یه محیط واقعی و مستقیم ساخته شده، نه برای اجرا شدن توی یه VM.

۳. **بازی که داری می‌کنی یادت بمونه، دیگه نباید جا بزنی**  
   اگه قراره جا بزنی، از اول این بازی رو نصب نکن.

> اگه به خدا اعتقاد داری، وقتی خشاب رو سرته بگو نجاتت بده.

---

## پیش‌نیازها

| مورد          | نسخه / توضیحات                              |
|---------------|---------------------------------------------|
| پایتون        | ۳.۱۰ به بالا                                |
| روبی          | اختیاری (برای تجربه‌ی کامل روایت توصیه می‌شه) |
| شبکه          | دو دستگاه که بتونن از طریق TCP به هم وصل بشن |

---

## نصب

### لینوکس / مک

```bash
git clone https://github.com/monji024/roulette.git
cd roulette
chmod +x install.sh
./install.sh

source .venv/bin/activate
python3 client/main.py
```

اگه روبی نصب نیست، نصبش کن:

```bash
# Debian/Ubuntu
sudo apt install ruby

# macOS (Homebrew)
brew install ruby
```

### ویندوز

```bat
git clone https://github.com/monji024/roulette.git
cd roulette
install.bat

.venv\Scripts\activate
python client\main.py
```

اگه روبی نصب نیست، از [rubyinstaller.org](https://rubyinstaller.org) دانلودش کن.

---

## چطور بازی کنیم

۱. یکی از بازیکن‌ها بازی رو هاست می‌کنه
۲. بازیکن دوم با IP و پورت هاست جوین می‌شه
۳. هر دو نفر یه اسلحه‌ی مشترک دارن
۴. تو هر نوبت فقط همون یه سؤال مطرح می‌شه
۵. برگشت نداره

---

## مشارکت

مشارکت خوش‌اومده — چه رفع باگ، چه بهتر شدن بازی، چه ایده‌ی تازه.

۱. ریپو رو فورک کن  
۲. یه برنچ جدید بساز  
۳. تغییراتت رو کامیت کن  
۴. پول ریکوئست باز کن

لطفاً روح بازی رو حفظ کن.

---

## لایسنس

[MIT](LICENSE)

---

<p align="center">
  <sub>شیش تا خونه، یه راستش. برگشت نداره.</sub>
</p>