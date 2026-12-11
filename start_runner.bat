@echo off
title pokerarena runner
wsl.exe --cd "%~dp0" -e bash -lc "./agent_runner.sh"
