@echo off
rem Starts the v2-vs-MIT-2017-winner run (about 2 hours) in WSL. Leave this window open.
title pokerarena fro116 run
wsl.exe --cd "%~dp0" -e bash -lc "bash ./target_run.sh fro 120 16; echo; echo Finished. Press Enter to close.; read"
