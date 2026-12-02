<img src="custom_components/greenbox/brand/icon.png" alt="" width="128" align="right">

# GreenBox for Home Assistant (unofficial)

Control the light of a [BerlinGreen GreenBox](https://berlingreen.com) indoor garden from Home Assistant over Bluetooth. Fully local, no cloud, no account.

> **Unofficial.** This project is not made by or affiliated with BerlinGreen. The Bluetooth protocol was reverse-engineered from one box (see [docs/PROTOCOL.md](docs/PROTOCOL.md)). Use at your own risk.

## Features

- **Light** with on/off, brightness and colour temperature (3000–6000 K), usable in automations and scenes like any other light. The app's presets (Growth, Medium, Ambient, Night light) are available as light effects.
- **Water tank empty** sensor (the box only knows wet or dry, no level), e.g. for a push notification.
- **The box's own schedule**: light-on time and duration for weekdays, plus an optional separate weekend schedule. It keeps running on the box even when Home Assistant is down. Times are shown in local time.
- **Diagnostic sensors** with the raw values of registers that are not decoded yet; reports are welcome.
- Discovered automatically as soon as Home Assistant sees the box over Bluetooth.

## Requirements

- Home Assistant 2025.2 or newer, with a Bluetooth adapter or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) within range of the box.
- Tested with the GreenBox (not the Plus). Other models or firmware versions may behave differently; please open an issue with the values of the diagnostic sensors.

## Installation

### HACS

1. HACS → ⋮ → **Custom repositories** → add `https://github.com/theqmz/ha-greenbox`, category **Integration**.
2. Install **GreenBox (BerlinGreen, unofficial)** and restart Home Assistant.

### Manual

Copy `custom_components/greenbox` into the `custom_components` folder of your Home Assistant configuration and restart.

## Setup

The box shows up under **Settings → Devices & services → Discovered**. If not, add the integration **GreenBox** manually and pick the box from the list.

## Good to know

- The box accepts only **one** Bluetooth connection at a time. The integration therefore connects briefly about once a minute to read the state, and for each command. If a read returns an incomplete register set, it disconnects and retries up to twice, with a two-second pause between attempts. The official app cannot connect while the integration is connected, and while the app is open, Home Assistant cannot reach the box.
- After a power cut the box starts with the light off and does not reliably report its state until the light is switched once. The integration detects the missing notification loop and writes "light off" at most once per update to wake it up (logged as a warning, time shown in the diagnostic sensor *Restart detected*). It then reads fresh registers rather than mixing them with the pre-wake data. It never switches the light on; switch it on again from your automation if needed. The LED channels are 0 after a power cut, so switch on with an effect or a brightness. If the read is incomplete even after the retries, Home Assistant shows the device as unavailable rather than assuming a stale state.
- With warm light only one of the three LED channels is on, so warm light reaches at most about 33 % brightness. The app behaves the same way.
- Colour temperatures between warm, neutral and cold are interpolated; they may differ slightly from the app.
- The box stores the schedule in UTC. After a daylight saving time change, set the time again (in Home Assistant or the app) if the light should keep switching on at the same local time.

## Contributing

To decode more of the protocol, see [docs/PROTOCOL.md](docs/PROTOCOL.md) and the small tool in [`tools/`](tools/). Especially wanted: the remaining registers (`T`, `f`, `r`), how the box keeps its clock, and the GreenBox Plus.

## License

[MIT](LICENSE)
