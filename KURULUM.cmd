@echo off
rem AREL Asistan'i ilk kez kurar (Python, kutuphaneler, modeller) ve tarayicida acar.
rem Kurulum bittikten sonra her acilista da kullanilabilir; tamamlanan adimlari atlar.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\kurulum.ps1"
