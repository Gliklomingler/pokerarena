@echo off
rem PSRO run (about 2 hours) in WSL: round robin, Nash mix, best response, repeat 3 times. Leave this window open.
rem Change the variant here: nlhe, shortdeck, bounty, auction, toss, exposed or discard17.
set VARIANT=nlhe
title pokerarena PSRO %VARIANT%
wsl.exe --cd "%~dp0" -e bash -lc "bash ./psro_run.sh %VARIANT% 120 16 3; echo; echo Finished. Press Enter to close.; read"
