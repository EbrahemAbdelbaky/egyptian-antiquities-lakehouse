PROVENANCE LAKEHOUSE - IMAGE LAB (the Viewer)
==============================================
Updated on 15 December 2026. This file says how to start the Viewer, what is on the screens and where each answer comes from.
Everything the Viewer shows about a photo is a SUGGESTION from visual similarity. It is not an identification and not an authentication.
The only model in the Viewer is Gemma (Gemma 4 E4B, fine-tuned as the assistant). There is no other photo model.

START
  Best: in PowerShell  py -3.14 D:\gold_app\assistant\start_all.py   (starts the language model with the newest adapter, then the Viewer,
  then the browser). Or the Viewer alone:  py -3.14 D:\gold_app\viewer\Viewer.py
  Close the old Viewer first (Ctrl+C in its window). After an update press Ctrl+F5 once in the browser.
  Do not use --mock for anybody who is judging the Viewer: it fakes the models and draws placeholder pictures.
  Close it before a long GPU job (a training run): the graphics card is shared.

  Options (the defaults are the right ones today)
    --emb       D:\data\gemma_index\viewer\gemma_fp.npz   Gemma's fingerprints of the Met + Cleveland + Louvre photos
    --out       D:\data\gemma_index\viewer                neighbour table and calibration
    --port 8765     --no-browser     --mock (test only)
    --no-ask    do not load the assistant (the Ask screen then says it is off)
    --cpu       keep the Viewer's own work on the processor, so the graphics card is free for the assistant's language model
    --ask-code  D:\gold_app\assistant   --ask-out  D:\gold_app\assistant\data   --ask-url  http://127.0.0.1:8770
  Options of older shortcuts that no longer exist are ignored (the Viewer prints which).
  Needs: torch + transformers, Tutor.py in D:\gold_app and Depth3D.py in viewer\.

WHAT IS ON THE SCREENS
  Ask         A conversation about the collection, with or without a photo. The answer comes from the museums' records; a safety check
              reads the answer and replaces it with the record's own words when it says something the records do not. The side panel
              lists the records used. Needs model_server.py running (py -3.14 D:\gold_app\assistant\model_server.py --adapter ...\run1_v3\lora).
              Without it the screen says "Demo mode" and answers are cut from the first record, with no language model.
  Identify    Drop a photo. First Gemma answers "Egyptian museum piece / not an Egyptian museum piece". If yes, the 5 closest objects of the
              collection are shown with a verdict (exact photo / probably the same object / similar objects / unlike the collection), and the
              guesses for period, object type, material and findspot are the vote of those 5 objects, with a line saying how many agree.
              Also the Tutor's explanation, a Nile map and a timeline. Nothing you drop is saved.
  Collection  All objects of the three museums with pages and filters, searched by the words in the records.
  3D          A button on the photo box, only for an object that has 2 or more photos. 3 or more photos stand in a ring you turn by
              dragging (or the arrow keys); 2 photos flip like a coin. A single photo has no 3D button (the depth-map tilt is switched
              off: set  const TILT_SINGLE = true;  in static\app.js to turn it on; it downloads Depth Anything V2 Small, Apache-2.0).
  Compare     Your photo against a collection photo, in a split view you drag.
  Atlas       The excavation sites on a Nile map, with the number of objects at each.
  Live test   Hidden photos, the museum's record next to the Viewer's answer and the five closest objects.
  "How far can you trust it?"   The measured retrieval numbers of the Gemma fingerprints, on screen. A last screen explains how it works.

WHERE EACH ANSWER COMES FROM
  Five closest objects     Gemma's vision tower gives one fingerprint per photo; the search is by cosine similarity over the photos of the
                           collection. The closeness scale is Gemma's own, so the "same object" bands are five bands with the same number
                           of photos in each (from retrieval_gemma_per_query.csv).
  Egyptian check           Gemma's own culture question (and the small learned check from train_gemma_gate.py when its file exists). Two answers
                           only. For a photo that is not Egyptian the Viewer shows no period, guesses, neighbours or story, plus a button
                           "Analyse it anyway". A photo already in the collection is simply "Egyptian: it comes from our collection".
  Guesses                  The vote of the 5 closest objects. The site is always worded "closest to", never as a finding.
  Numbers                  The measured numbers of the assistant and of the app are in the paper; the Viewer does not repeat them here.

FILES
  viewer\Viewer.py            the server and the engine           viewer\static\       the screens (app.js, screens-a.js, screens.css, index.html)
  viewer\Depth3D.py           depth layers for the 3D tilt        viewer\data\         Louvre English word lists, atlas
  viewer\tools\               builds index.html from the pieces   D:\gold_app\Tutor.py  the explanation and the confidence words
  D:\gold_app\assistant\gemma_analyze.py   Gemma's fingerprints and culture check for a dropped photo
