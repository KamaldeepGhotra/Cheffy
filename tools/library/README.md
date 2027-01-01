# Building the recipe library

Turns open data into `backend/app/library/library.json.gz`. Run it only when the sources or the rules change; the app just loads the file.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python build.py ~/cheffy-library-data   # downloads about 25 MB the first time
.venv/bin/python -m pytest
```

It prints a report. Compare it with the last one before committing a new file.

- `exclude.txt`: recipes left out, with the reason.
- `../../backend/app/library/similar.json`: recipes for nearly the same dish, which the app folds together. One line per dish, checked by hand. Same title with a different number is usually the same dish; a vegan or gluten-free version is not.
- `../../backend/app/library/labels.csv`: the cuisine and kind of dish of every meal, how well known it is to home cooks in North America (3 is well known, 1 is not) and whether it is a full meal. Set by hand. The app's tests fail until a new meal has a row here.
- `../../backend/app/library/rewrites.txt`: our own steps, time and seasonings for 374 well-known meals, used instead of the library's. `@key | minutes | about the dish`, then one step per line. `!old line => new line | amount | unit` corrects an ingredient, `!old line => -` takes it out and `!+line | amount | unit | name` adds one. Nobody has cooked these versions yet. `build_rewrites.py` put the file together and checks it.
- `foods.csv`: which USDA food each ingredient is, and what a piece or a can of it weighs. Checked by hand. Add rows here to give more recipes nutrition.

The test fixtures are real recipes from the sources, under the licences in `backend/app/library/LICENCE.md`.
