@echo off
rem ============================================================================================================
rem  RUN_CLIP_ALL.bat  -  one command, then leave it.  It makes the CLIP-L/14 fingerprints of ALL photos, joins them with the
rem  DINOv2 ones, and tests whether the trained head gets better with CLIP.  Nothing that exists is changed:
rem    new:  D:\data\bronze\embeddings\clip-l14.npz           (Met + Cleveland)
rem    new:  D:\data\bronze\embeddings_louvre\clip-l14.npz    (Louvre)
rem    new:  D:\data\bronze\embeddings_all_clip\              (the two joined, DINOv2 + CLIP, same photo order as embeddings_all)
rem    new:  D:\gold_app\features_compare\{dino,clip,both}\   (the head tested with each kind of fingerprint)
rem  If it stops half way, run it again: a step whose result file is already there is skipped.
rem  Close the Viewer first (the graphics card is needed).   Needs: the GPU, about 2 GB free on D:, roughly 1 to 1.5 hours.
rem ============================================================================================================
setlocal
set "G=D:\gold_app"
set "B=D:\data\bronze"
set "PY=py -3.14"
cd /d %G%

echo [%time%] 1/5  CLIP fingerprints: Met + Cleveland
if exist "%B%\embeddings\clip-l14.npz" (echo      already there - skipped) else (
  %PY% "%G%\Embed-Images.py" --model clip-l14
  if errorlevel 1 goto fail
)

echo [%time%] 2/5  CLIP fingerprints: Louvre
if exist "%B%\embeddings_louvre\clip-l14.npz" (echo      already there - skipped) else (
  %PY% "%G%\Embed-Images.py" --model clip-l14 --jobs "%B%\louvre_photos\louvre_jobs.csv" --out "%B%\embeddings_louvre" --workers 0 --batch 32
  if errorlevel 1 goto fail
)

echo [%time%] 3/5  join the two sets (DINOv2 + CLIP)
if exist "%B%\embeddings_all_clip\clip-l14.npz" (echo      already there - skipped) else (
  %PY% "%G%\Merge-Embeddings.py" --a "%B%\embeddings" --b "%B%\embeddings_louvre" --out "%B%\embeddings_all_clip" --models dinov2-base clip-l14
  if errorlevel 1 goto fail
)

echo [%time%] 4/5  the head with DINOv2 only / CLIP only / both (period, kind, site, material, year; the strict test on new lots)
if not exist "%G%\features_compare\dino\results.csv" (
  %PY% "%G%\Train-ImageHead.py" --emb "%B%\embeddings_all_clip" --features dino --quick --no-final --out "%G%\features_compare\dino"
  if errorlevel 1 goto fail
)
if not exist "%G%\features_compare\clip\results.csv" (
  %PY% "%G%\Train-ImageHead.py" --emb "%B%\embeddings_all_clip" --features clip --quick --no-final --out "%G%\features_compare\clip"
  if errorlevel 1 goto fail
)
if not exist "%G%\features_compare\both\results.csv" (
  %PY% "%G%\Train-ImageHead.py" --emb "%B%\embeddings_all_clip" --features both --quick --out "%G%\features_compare\both"
  if errorlevel 1 goto fail
)

echo [%time%] 5/5  the three side by side
%PY% "%G%\Compare-Features.py"
echo.
echo [%time%] ALL DONE.  Tell Claude to read the screen
exit /b 0

:fail
echo.
echo [%time%] A STEP FAILED (the message is above this line). Tell Claude to read the screen
exit /b 1
