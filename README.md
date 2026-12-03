<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/lang-English-1f6feb?style=flat-square" alt="English"></a>
  <a href="fa.md"><img src="https://img.shields.io/badge/lang-فارسی-2ea043?style=flat-square" alt="فارسی"></a>
</p>

<h1 align="center">ROULETTE</h1>

<p align="center">
  <strong>Six chambers. One truth. No going back.</strong>
</p>

<p align="center">
  <a href="https://github.com/monji024/roulette/stargazers"><img src="https://img.shields.io/github/stars/monji024/roulette?style=for-the-badge&logo=github" alt="Stars"></a>
  <a href="https://github.com/monji024/roulette/network/members"><img src="https://img.shields.io/github/forks/monji024/roulette?style=for-the-badge&logo=github" alt="Forks"></a>
  <a href="https://github.com/monji024/roulette/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-informational?style=for-the-badge" alt="License"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Ruby-Optional-CC342D?style=flat-square&logo=ruby&logoColor=white" alt="Ruby">
  <img src="https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey?style=flat-square" alt="Platform">
  <img src="https://img.shields.io/badge/Players-2-red?style=flat-square" alt="Players">
</p>

<p align="center">
  <img src="r.gif" alt="Roulette" width="480">
</p>

<p align="center">
  <strong>Six bullets. Six chances.</strong><br>
  Don't be a coward — this game is all or nothing.<br>
  Death or life.<br>
  Feeling brave? Come play.
</p>

<p align="center">
  If you like it, give it a <strong>⭐ Star</strong>.<br>
  Want to contribute? <strong>Fork</strong> it.
</p>

---

## What is this?

**ROULETTE** is a terminal game that is played **only by two people**.

Two players share one gun, a live TCP connection, and the same question every turn:

> Is the next one the real one?

The entire game engine (logic, networking, and user interface) is written in **Python**.  
A separate narrative layer written in **Ruby** builds the atmosphere and storytelling.  
Ruby is optional — the game works without it, just with a simpler experience.

---

## ⚠ Game Rules

By running and entering the game, you accept these rules:

1. **Entering the game means you have accepted the rules.**  
   This warning is shown only once. The rules screen appears a single time before you host or join. That is the only warning you will receive.

2. **You are not allowed to run this game inside virtual machines.**  
   This game is designed for a real, direct environment — not for execution inside a VM.

> If you believe in God, when the cylinder is pointed at your head… say it will save you

---

## Requirements

| Component     | Version / Notes                          |
|---------------|------------------------------------------|
| Python        | 3.10 or higher                           |
| Ruby          | Optional (recommended for full narrative)|
| Network       | Two machines that can reach each other via TCP |

---

## Installation

### Linux / macOS

```bash
git clone https://github.com/monji024/roulette.git
cd roulette
chmod +x install.sh
./install.sh

source .venv/bin/activate
python3 client/main.py
```

If Ruby is not installed:

```bash
# Debian / Ubuntu
sudo apt install ruby

# macOS (Homebrew)
brew install ruby
```

### Windows

```bat
git clone https://github.com/monji024/roulette.git
cd roulette
install.bat

.venv\Scripts\activate
python client\main.py
```

If Ruby is not installed, download it from [rubyinstaller.org](https://rubyinstaller.org)

---

## How to Play

1. One player hosts the game
2. The second player joins using the host’s IP and port
3. Both players share the same revolver
4. On every turn the only question that matters is asked
5. There is no going back


---

## Contributing

Contributions are welcome.

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Open a Pull Request

Please keep the spirit of the game intact

---

## License

[MIT](LICENSE)

---

<p align="center">
  <sub>Six chambers. One truth. No going back</sub>
</p>