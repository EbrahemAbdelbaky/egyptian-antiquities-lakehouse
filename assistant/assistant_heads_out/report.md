# Assistant heads - results

## Egyptian check (web half 1: 693 Egyptian, 787 other; cut-off chosen on half 0)
accepts Egyptian 69.8% [66.3-73.1]   rejects other 88.9% [86.6-90.9]   AUROC 0.890

FINAL check, balanced cut-off (head + Gemma word + closeness): accepts Egyptian 79.9% [76.8-82.8]   rejects other 87.4% [84.9-89.6]   AUROC 0.915

## Per kind of photo (web half 1): share judged right, head alone / final check
web_egypt_display              n=121   61.2% / 69.4%
web_egypt_funerary             n=137   78.1% / 83.9%
web_egypt_reliefs              n=105   82.9% / 92.4%
web_egypt_small                n=113   67.3% / 84.1%
web_egypt_statues              n=108   68.5% / 85.2%
web_egypt_vessels              n=109   60.6% / 65.1%
web_other_etruscan             n= 85   85.9% / 87.1%
web_other_greek_pottery        n=126   96.0% / 96.8%
web_other_greek_sculpture      n=134   91.0% / 88.1%
web_other_greek_terracotta     n=100   95.0% / 92.0%
web_other_near_east            n=124   81.5% / 79.0%
web_other_roman                n=137   94.9% / 95.6%
web_other_world                n= 81   71.6% / 65.4%

## Prediction (grouped test, mean of seeds)
          accuracy     sd   top3  baseline         n
task                                                
era          0.637  0.013  0.868     0.288  8094.333
material     0.796  0.018  0.924     0.170  2949.667
site         0.523  0.035  0.694     0.143  3327.000
type         0.804  0.026  0.909     0.118  8828.667
