@echo off
rem Starts the v2-vs-GTO-Wizard run (about 2 hours) in WSL. Leave this window open.
title pokerarena gtow run
wsl.exe --cd "%~dp0" -e bash -lc "bash ./gtow_run.sh 120 16; echo; echo Finished. Press Enter to close.; read"
