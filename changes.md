# Changes `opencplc`

## `0.6.4` Loops

- Lint finds loops keeping core, torn shared data, endless waits and unread `static` variables
- Thread stacks count shell commands and other callbacks

## `0.6.3` Record

- Release record names tag, firmware version and board variant
- `release` field gone from record, `make verify` names release by record file

## `0.6.2` New chips

- STM32G474, STM32H743 and STM32C562 join `-c`: Cortex-M4F, M7 and M33
- `--lock` covers G4 too, refuses H7 and C5
- Fix: G0C1 debugger without registers on Linux

## `0.6.1` Release

- `make dist` builds same image from same commit on any computer, `make verify` checks it
- Prepared for Docker: read-only keys folder, no hang without console
- `-o`, `-m`, `--plc`, `--drv` and `--boot` set up existing project too
- Folders starting with dot stay out of projects and builds, `.tests` aside
- Thread stacks moved from every build to `make lint`
- Fix: password prompt hiding failed paste

## `0.6.0` Encryption

- Path, `./app` or `D:/repos/app`, loads local project from outside workspace
- `--cipher` and `make dist CIPHER=` encrypt update image, `--sign` replaces `--keygen`
- Lint turns more rules on by default, MISRA C by number on request

## `0.5.3` Lint

- `make lint` checks threads, interrupts, stacks, values and headers, then runs cppcheck and gcc `-fanalyzer`
- `lint.yaml` turns on more rules and keeps exceptions with reasons
- Chip build prints stack of each thread and compiles with MISRA C warnings

## `0.5.2` Ignore

- `ignore` in `opencplc.json` leaves projects off `-l`, patterns as in `.gitignore`
- `.tests/` with own `main.h` belongs to project above: left off `-l`, `-r` inside it reloads project

## `0.5.1` One bootloader

- Bootloader of Core built with each image that includes `boot.h`
- `--keygen NAME COUNT` adds product key and spare ones to `boot.h`
- Builds sign with development key, `make dist` with product key
- `make update` sends image over console
- `--lock 0` clears every write protection

## `0.5.0` Tests

- `make test` runs `.tests/*.c` on computer, `opencplc opencplc/<version>` tests Core itself
- GitHub builds and tests project repository through `project.yml`
- Project in `opencplc/<version>/` builds with that Core, `PRO_FRAMEWORK` not needed
- `-f`, `-b` and `-c` build on other Core or hardware until plain load, `main.h` untouched

## `0.4.9` Program from dist

- `--program` alone sends newest `.hex` from `make dist`
- Errors say what to change and where

## `0.4.8` Key bootloader

Breaking: `PRO_VERSION` becomes `PRO_FRAMEWORK`, required in `main.h`.

- `PRO_BOOT_KEY` puts image under `key` bootloader, every build signed
- `--keygen NAME` makes product key, `make dist` signs with it
- `--lock` locks board for production, `--lock 0` unlocks
- Core refuses build from older Forge

## `0.4.7` Mailbox fix

- Fix: update refused after flashing with 0.4.6

## `0.4.6` Flash fixes

- `make flash`, F5 and `--program` drop unfinished update, flashed image stays
- `--program` takes paths with spaces

## `0.4.5` One flash file

- `make flash` and F5 send one file, bootloader and image, CRC from Forge
- `make dist` with bootloader: `.hex` full image, `.bin` image alone for an update
- `--program FILE.hex` sends a file from dist, no build
- `make stack` finds STM32CubeProgrammer

## `0.4.4` Own tools

- Tools land in `%LOCALAPPDATA%/OpenCPLC` and every build uses them, PATH plays no part

## `0.4.3` Core download

- `make` works when a path holds spaces
- `-f VER` alone downloads a Core version, nothing else
- `make stack` runs script through bash Git brings

## `0.4.2` Bootloader

- `-B --boot` links image into one of two slots behind Core bootloader
- `make flash` programs bootloader and image
- `Os` joins optimization levels
- Drivers may nest in `dvr/`, found by name

## `0.4.1` Board names and radio stack

- `name` and `reserve_kB` in board manifest
- `make stack` flashes CPU2, `-e --demo` clones Demo
- STM32WB55 keeps 832kB, wireless stack owns the rest

## `0.4.0` Boards and drivers outside PLC

Breaking: `-b custom` is gone,
`PRO_BOARD_CUSTOM` becomes `PRO_BOARD_None` with `PRO_PLC true`.

- Boards come from `brd/`, drivers from `dvr/`, both work without PLC layer
- `PRO_PLC` holds that layer, `--plc` adds it without a board
- `--dvr` picks drivers for a new project
- `-u` replaces executable next to itself

## `0.3.1` Rebuild only what changed

- Save no longer rebuilds whole project, only what changed
- Overwrites in `main.h` apply on every include

## `0.3.0` One workspace, many builds

Breaking: fixed layout _(`projects/`, `opencplc/`, `build/`)_,
`opencplc.json` keeps `version` and `stlink`.

- Each project owns its `makefile`, `flash.ld` and build directory
- `make` reloads project itself after a change in `main.h` or source tree
- Boards come from Core, a directory in `plc/brd` with `.ini` manifest

## `0.2.1` HTTPS & startup order

- Downloads over HTTPS, remote names validated
- Toolchain follows project platform, not flag

## `0.2.0` ST-Link & versions

- Bind a programmer to a project, so `make flash` hits right board
- Toolchains land in system PATH _(admin console required)_
- A version is a folder in `opencplc/`, cloned from GitHub when missing

## `0.1.3` Windows fixes

- Installed toolchains work right away, without reopening console
- Windows command environment is detected automatically

## `0.1.2` Fix

- Linker scripts ship with the package again

## `0.1.1` Packaging

- `xaeian` declared as a dependency and templates bundled, so `pip install` gives a working tool

## `0.1.0` Initial release

- One command to create, load, download and build an OpenCPLC project
- Targets STM32G0, STM32WB and HOST _(Windows/Linux)_
- Installable with `pip`
