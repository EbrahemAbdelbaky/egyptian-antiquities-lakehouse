PROVENANCE LAKEHOUSE - IMAGE LAB (the Viewer)
==============================================
Written on 4 December 2026 for the version that is on this computer today. This file is the only text about the Viewer: it
says how to start it, what is on the screens, where every answer comes from and how far each answer can be trusted.
Everything it shows is a SUGGESTION from visual similarity. It is not an identification and not an authentication.

START
  Double-click  OPEN_VIEWER.bat  on the Desktop (it starts the Viewer and opens Chrome by itself; the first start takes about a
  minute). Or in PowerShell:
      py -3.14 D:\gold_app\viewer\Viewer.py
  Close the old Viewer first (Ctrl+C in its window). After an update press Ctrl+F5 once in the browser (it keeps old style files).
  You should see "loading clip-l14 for the Egyptian check" and "Egyptian check: ON - says 'yes' from 0.32".
  Do not use --mock for anybody who is judging the Viewer: it fakes the models and draws placeholder pictures.
  Close it before a long GPU job (RUN_CLIP_ALL.bat, a training run): the graphics card is shared.

  Options (all have a default that is the right one today; OPEN_VIEWER.bat passes only the first three)
    --emb       D:\data\bronze\embeddings_all\dinov2-base.npz        DINOv2-base fingerprints of the Met + Cleveland + Louvre photos
    --out       D:\gold_app\image_model_output_v3                    neighbour table and calibration (made by Eval-Neighbors.py, Tutor.py)
    --gate      D:\gold_app\gate_output_v2\egypt_gate.npz            the Egyptian check, version 2 (without it the check is OFF)
    --head      D:\gold_app\image_head_output\image_head_final.joblib the trained head: period, kind of object, site, material
    --clip-emb  D:\data\bronze\embeddings_all_clip\clip-l14.npz      CLIP-L/14 fingerprints of the same photos: "What it looks like" and the trained head
    --no-gate   switch the Egyptian check off          --port 8765     --no-browser     --mock (test only)
    --no-ask    do not load the assistant (the Ask screen then says it is off)
    --cpu       keep the photo models on the processor, so the graphics card is free for the assistant's language model
    --ask-code  D:\gold_app\assistant   --ask-out  D:\gold_app\assistant\data   --ask-url  http://127.0.0.1:8770   (where the assistant lives; defaults are right)
  A missing --head or --clip-emb file is not an error: that part is simply switched off and the Viewer says so.
  Needs: torch + transformers (already there), the DINOv2-base and CLIP-L/14 weights (Hugging Face cache; CLIP-L/14 is about 1.7 GB,
  downloaded once). Tutor.py, Embed-Images.py, EgyptGate.py and Depth3D.py must stay in D:\gold_app (Depth3D.py in viewer\).

WHAT IS ON THE SCREENS
  Ask         (added 7 December) A conversation about the collection, with or without a photo. The answer comes from the museums'
              records (the 3 closest to the question, or the closest objects of the photo from Identify's models); a safety check reads
              the answer and replaces it with the record's own words when it says something the records do not. The side panel lists the
              records used. Needs the assistant's folder (D:\gold_app\assistant) and, for the real model, model_server.py running
              (py -3.14 D:\gold_app\assistant\model_server.py --adapter ...\lora). Without it the screen says "Demo mode" and answers are
              cut from the first record, with no language model. Start the Viewer with --cpu while the model server runs.
  Identify    Drop a photo. First the Egyptian check answers "Egyptian museum piece / not an Egyptian museum piece" (see below). If yes:
              ONE answer for each line, under "Best guess", each with its confidence and how often answers that sure were right on lots
              the model had never seen:
                Period          one of 13 periods
                Object type     one of about 28 kinds
                Material        Met + Cleveland words only (the Louvre table has no material column)
                Closest findspot  an excavation site. Always worded "closest to", never as a finding (see the limits)
              The answer is the trained head's (see below). The 5 closest objects of the collection, with a verdict (exact photo /
              probably the same object / similar objects / unlike the collection), are the evidence: each line says how many of them
              agree ("4 of 5 closest objects with a record agree"). Also the Tutor's explanation, a Nile map and a timeline.
              If the head cannot run (CLIP file or Egyptian check missing) or the photo is already in the collection (a sample or an
              exact match), the Viewer shows the vote of the 5 closest objects instead, as before.
              One rating for every line, the same everywhere (also on the vote of the 5 closest objects): five keys (ankhs) filled by how
              often answers like this one were right on lots the model had never seen (90% or more: five keys, 80%: four, 60%: three,
              40%: two, less: one), then the word High (80% or more) / Fair (60% or more) / Low and the percentage. The keys are NOT the
              number of neighbours that agree: that number is in the small line under the answer.
              Nothing you drop is saved: the photo is read into memory, fingerprinted, and forgotten.
  Collection  All objects of the three museums with numbered pages (1 2 3 ..., Previous / Next, a box to jump to a page) and filters.
              "What it looks like": type a few words ("a blue faience figure with a ram head") and the collection is ordered by how
              well the photos match the words (CLIP-L/14, nothing is trained on our photos). It matches looks, not records: a word that
              is in the record but not visible in the photo will not help.
  3D          A button on the photo box, only for an object that has 2 or more photos. 3 or more photos stand in a ring that you turn
              by dragging (or the arrow keys); 2 photos flip like a coin. Press 2D to go back to the flat photo (move, zoom, rotate,
              search a part). A single photo has no 3D button. The code to tilt a single photo with a depth map is in the folder but
              switched off: set  const TILT_SINGLE = true;  in static\app.js to turn it on. It needs Depth Anything V2 Small
              (Apache-2.0, about 100 MB, downloaded once on first use, then runs on the GPU); without it the tilt uses a rough depth
              from the outline and says so at the bottom of the 3D view.
  Compare     Your photo against a collection photo, in a split view you drag.
  Atlas       The excavation sites on a Nile map, with the number of objects at each.
  Live test   Three plain steps and a scoreboard: hidden photos, the museum's record next to the Viewer's answer and the five closest
              objects (the true one is ringed). Optional "Guess the period first", so you can compete with the Viewer.
  "How far can you trust it?"   The measured numbers of the check and of the models, on screen. A last screen explains how it works.

WHERE EACH ANSWER COMES FROM
  Five closest objects     DINOv2-base (facebook/dinov2-base, used as published, never trained by us). Fingerprint = class token + mean of
                           the patch tokens, one fingerprint per photo, search by cosine similarity over the photos of 44,856
                           objects (Met, Cleveland, Louvre). Same-object search: 0.411 first result, 0.524 in the first 5 (Met 0.540, Cleveland 0.547,
                           Louvre 0.305; a blind guess is 0.0000). The nearest other object shares its period for 71.5% of objects and
                           its kind of object for 61.0% (chance 15.0% and 1.6%).
  The answers (Best guess) D:\gold_app\Train-ImageHead.py. The fingerprint model stays frozen. A small neural
                           network (PCA 512 -> 1024 units) is averaged with a 15-nearest-neighbour vote; the object's answer is the
                           mean of the answers of its photos. Trained on Met + Cleveland + Louvre labels (the Louvre list was downloaded
                           to about 85.5%; every Louvre number is about that part). Photos that are the same file for several
                           objects (3,034, probably placeholders) are left out.
                           Why one answer and not two: the vote of the 5 closest objects was merged into the head's answer and measured on
                           lots held out (7,888 / 8,748 / 3,290 / 2,882 objects for period / kind / site / material). Alone the 5 closest
                           objects are right 60.0 / 78.1 / 46.9 / 63.5%, the head 65.1 / 82.0 / 50.6 / 71.4%; the best mix gains at most
                           0.35 points (period) and next to nothing for the other three, because the head already contains a nearest-photo vote.
                           (A separate test of this one question, so these are not the figures of the full-test table.) So the head's answer is
                           shown alone and the 5 objects are the evidence next to it.
  Egyptian check           see the next section.

HOW FAR THE HEAD CAN BE TRUSTED (Train-ImageHead.py; all numbers are in image_head_output\image_head_report.md)
  The number to quote is "new lots": whole acquisition lots / inventory series are held out, so no photo of the test object's own
  find is in the training. "New museum" trains on two museums and tests on the third: the strictest test.

                      new lots (right / in first 3)   always the commonest answer   new museum: Met / Cleveland / Louvre
    period (13)       65.3% / 86.1%                    27.1%                         47.3% / 30.6% / 37.8%
    kind of object    81.9% / 93.2%                    13.1%                         63.4% / 56.5% / 62.5%
    site              50.4% / 65.1%                    17.7% (a)                     3.5% / - / 5.1%   (about chance)
    material          71.0% / 89.1%                    18.6% (a)                     46.7% / 69.1% / -   (Met+Cleveland only)
    (a) the commonest answer among the test objects themselves (site: Saqqara 17.7%, material: limestone 18.6%). The report file
        quotes the commonest answer of the TRAINING instead (site 1.3%, material 15.4%): that is lower, because those lots are not in
        the test, so it makes the models look better than they are. Compare with the figures in this table.
  Plainly:
    * The period is right about 2 times in 3 on lots the model never saw, but in a museum it has never seen only 31-47%.
    * The SITE from a photo alone is weak. On a new museum it is close to chance. That is why the Viewer says "closest to ...".
      A site is much better predicted from the photo plus the museum record (Train-SiteFusion.py: 80.9% against 79.5% for the record
      alone, 49.2% for the photo alone, on new lots; this is not wired into the Viewer).
    * A photo gives away its museum (94.0% of objects). So part of a high result inside one mixed test is "recognise the museum".
      That is why the table shows the new-museum numbers next to the new-lot numbers.
    * Never measured on phone photos, small museums or auction catalogues.
    * The head reads DINOv2 and CLIP-L/14 fingerprints side by side (since 4 December 2026; before that DINOv2 only). Full test against
      the DINOv2-only head, same photos, lots and museums: better in 18 of 20 comparisons, equal in 1, worse in 1 (the period when the
      Louvre is the new museum: 40.0% to 37.8%). The cost: the photo gives away its museum more (94.0% against 88.7%). The head needs the
      CLIP file (--clip-emb) and the Egyptian check switched on (it makes the CLIP fingerprint of a dropped photo); if either is missing
      the Viewer starts without the head. The site + record test above (80.9%) used the DINOv2-only photo head and was not repeated.
      Go back to DINOv2 only: Train-ImageHead.py (default features) and copy its files into image_head_output.
  For the 5,503 Louvre objects without a period, era_suggestions_undated_louvre.csv (image_head_output) lists up to three suggested
  periods with the measured accuracy at that confidence. It is a list of suggestions to check, not data to load into the Gold layer.

THE EGYPTIAN CHECK (what a doctor should know)
  Every photo you drop gets one of two answers: "This is an Egyptian museum piece" or "This is not an Egyptian museum piece".
  There is no "not sure". For a photo that is not Egyptian the Viewer shows by default NO period, NO guesses, NO neighbours and NO story: only the
  answer and the evidence, plus a button "Analyse it anyway" (for a photo you know is Egyptian, for example an excavation photo with
  hands and soil: the check was trained on museum photographs and refuses about 15% of real Egyptian photos). Pressed, the Viewer shows
  the answers with a warning that the check said no, so read them as guesses. A photo that is too small, too flat or too elongated is answered "This photo cannot be checked" (that is
  about the photo, not about the piece). A photo that is already in the collection is simply "Egyptian: it comes from our collection".

  How the answer is made (version 2, the one in use)
    1. Description match. CLIP-L/14 (made by OpenAI, used as it is; nothing is trained on our photos) compares the photo with 246 written
       descriptions: Egyptian ones ("an ancient Egyptian ushabti figure") and others ("a Greek vase", "a photo of a cat"). The share of
       the match that goes to the Egyptian descriptions is the first number.
    2. Collection closeness. How close the photo is to the nearest objects of our collection (Met + Cleveland, DINOv2 fingerprints):
       the closest one, and the average of the closest five.
    3. A very small model (three numbers in, one probability out) puts them together. One cut-off (0.317) turns the probability into the
       answer. The cut-off was chosen on photos from a museum the model had not seen.
  Why not a model trained on our photos: the first version did that and it learned how the Met and Cleveland photograph their pieces.
  On photos from a museum it had not seen it accepted only about 55% of real Egyptian pieces. Version 2 accepts about 85%.

  How it was measured (Train-EgyptGate2.py; full tables in gate_output_v2\egypt_gate_report.md and on the trust screen)
    - Each Egyptian museum was held out in turn: the collection and the small model were rebuilt WITHOUT it, then it was asked about its
      own photos. Real Egyptian pieces accepted: Met 87.9%, Cleveland 86.6%, Louvre 79.2% (average 84.6%). The Cleveland figure is a
      little optimistic: some of its objects are in the Met collection too.
    - Each non-Egyptian group was held out in turn and every group counts the same however big it is. Rejected: 79.4% on average.
      Everyday photos (Commons photos, paintings, prints, photographs) are rejected 99-100% of the time.
    - On 2,950 photos from Wikimedia Commons (visitors' pictures from many museums; nothing there was used to build the check or to
      choose its cut-off): 83.5% of Egyptian pieces accepted, 77.2% of the others rejected, balanced 80.3%, AUROC 0.874.
    - Where it fails, plainly:
        Greek and Roman objects      36.8% rejected  (63% wrongly called Egyptian)
        Near Eastern objects         45.2% rejected  (55% wrongly called Egyptian)
        Africa / Oceania / Americas  52.0% rejected
        Islamic art                  58.3% rejected
        Medieval                     67.3% rejected
      and about 1 real Egyptian piece in 6 or 7 from a museum the model has not seen is called "not Egyptian".
    - What each part adds (average over museum x group, 1.00 = perfect): description match alone 0.901, collection alone 0.794, both 0.912.
    - A second version (gate_output_v3) was trained with the Louvre inside the collection. It was NOT adopted: on the web photos it
      accepts 84.4% but rejects only 71.9% (balanced 78.2%, AUROC 0.865), worse than version 2 (80.3%, 0.874). It stays in the
      folder as the evidence for that decision.

  Limits to say out loud
    * The non-Egyptian photos that were tested are mostly museum objects of other cultures, the hardest kind. Only 51 everyday photos
      were tested, so "everyday photos are always rejected" rests on 51 photos.
    * The Egyptian photos come from three museums (Met, Cleveland, Louvre) plus the web test. A photo from another source (a visitor's
      phone, a small museum, an auction catalogue) can behave differently; the numbers are the closest honest estimate, not a promise.
    * A pyramid, a temple or a tourist scene is Egyptian but not a museum piece: the check looks for museum pieces.
    * With only two answers, every photo the model is unsure about is forced into yes or no; those are counted as mistakes above. The
      cut-off can be changed (Train-EgyptGate2.py --rule fa --fa-neg 0.05 = at most 5% of the non-Egyptian photos may be called
      Egyptian); stricter means more real Egyptian pieces rejected. The table "How strict should 'egyptian' be?" in the report shows the
      price of each choice.
    * The Louvre photos are only used inside this project (they are not published or shared). See the licence notes.

FILES
  viewer\Viewer.py            the server and the engine           viewer\static\       the screens (app.js, screens-a.js, screens.css, index.html)
  viewer\Depth3D.py           depth layers for the 3D tilt        viewer\data\         Louvre English word lists, atlas
  viewer\tools\               builds index.html from the pieces   D:\gold_app\EgyptGate.py   runtime of the Egyptian check (numpy only)
  D:\gold_app\Tutor.py        the explanation and the confidence words (reads image_model_output_v3\tutor_calibration.json)
  D:\gold_app\Embed-Images.py the same fingerprint code the Viewer uses for a dropped photo
  Models used: gate_output_v2\egypt_gate.npz, image_head_output\image_head_final.joblib, the fingerprint files named above.
