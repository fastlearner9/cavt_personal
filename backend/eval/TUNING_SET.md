# Tuning set freeze

The 30-question set at `questions_phase3.jsonl` is the tuning set.

It must not be replaced or edited after the freeze. The expected holdout set
is `eval/holdout_v2.jsonl`, but it is not present in this repository and must
be supplied separately by the user during Phase D.

The post-fix 10/29 citation result was measured at commit `55322f4`
(`Improve extractive evidence selection`). It means the result after ranking
extractive evidence by question terms and selecting a second citation for
conflict questions.
