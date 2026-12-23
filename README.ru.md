# PC Monitor на ESP32 + OLED / TFT

[English](README.md) | **Русский**

[![Release](https://img.shields.io/github/v/release/z30192812-wq/pc-monitor?style=flat-square)](https://github.com/z30192812-wq/pc-monitor/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)](LICENSE)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4?style=flat-square)](https://github.com/z30192812-wq/pc-monitor/releases/latest)

[![Скачать установщик](https://img.shields.io/badge/Скачать-Windows%20установщик-2ea44f?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/z30192812-wq/pc-monitor/releases/latest)

![PC Monitor](docs/social-preview.png)

Небольшой аппаратный монитор: ПК отправляет на **ESP32** загрузку CPU, RAM,
GPU, температуры, графики и дополнительные метрики по USB или Wi-Fi, а плата
показывает их на **OLED или цветном TFT**. В Windows-приложение встроен
установщик прошивки, поэтому вручную запускать `mpremote` не нужно.

Плата работает на **MicroPython**. USB работает без роутера и IP-адреса;
дополнительно есть режим Wi-Fi/UDP и Arduino-вариант.

**Если проект полезен — поставь ⭐: это помогает другим его найти.**

## Установка

Скачай **PC-Monitor-Setup-1.2.0.exe** со страницы
[Releases](https://github.com/z30192812-wq/pc-monitor/releases/latest).

- Python на целевом ПК не нужен — приложение и инструменты уже внутри.
- Установка в `%LOCALAPPDATA%\Programs\PC Monitor`, без прав администратора.
- Создаются ярлыки в меню «Пуск» и, по желанию, на рабочем столе.
- Можно включить автозапуск монитора после входа в Windows (по умолчанию
  включён; галочку **Start the monitor automatically** можно снять при установке).
- Плата ищется автоматически: оставь поле **COM ports** пустым — монитор
  сканирует ESP32 по USB, поддерживает распространённые USB-UART
  переходники и переподключается, если плата появилась позже.
- Внутри уже есть прошивка, драйверы дисплеев и образ MicroPython для ESP32-S3.
- При первом запуске приложение само предложит установить прошивку на плату.
- Настройки хранятся в `%APPDATA%\PC Monitor`.

Установщик не подписан. Если Windows покажет SmartScreen, выбери
**More info → Run anyway**.

Есть и портативный вариант:
**PC-Monitor-1.2.0-portable.zip** на той же странице Releases.

## Что умеет

- CPU: загрузка и частота; RAM; GPU; температуры CPU/GPU; ping.
- Графики в стиле диспетчера задач, 60 отсчётов.
- Монохромные дисплеи: SSD1306, SSD1309, SH1106, SH1107; от 64×32 до 128×128.
- Цветные дисплеи: ST7789, ILI9341, ST7735, SSD1351.
- На цветных экранах значения становятся **жёлтыми от 80** и **красными от 90**.
- Дополнительные метрики на экранах от 96 px: VRAM, скорость сети, диск,
  вентиляторы, FPS.
- Настройки: выбор отображаемых пунктов, интервал CPU, отключение экрана,
  пробуждение дисплея ПК, автозапуск, снег на фоне.
- Анимации, когда ПК спит, и автоматическое выключение/включение экрана.

## Источники данных

- **FPS** — RivaTuner Statistics Server (RTSS) должен быть запущен.
- **Вентиляторы** — SpeedFan.
- **GPU / VRAM** — GPUtil или `nvidia-smi`; без поддерживаемой видеокарты
  значения могут быть `N/A` или `0`.

## Проверено

Физически проверена связка **ESP32-S3 + SSD1306 128×64** по USB. Остальные
дисплеи и платы реализованы, но требуют проверки на конкретном железе.
Цветные драйверы и большие макеты проверены программно, без реальной цветной
панели.

## Для разработчиков

Исходники, инструкции по ручной загрузке, сборке установщика и описанию
дисплеев — в [README.md](README.md) и папке `packaging/`.

```powershell
git clone https://github.com/z30192812-wq/pc-monitor.git
cd pc-monitor
python -m pip install -r requirements.txt
settings.bat
```
