"""Which ingredient on hand can stand in for one a recipe asks for.

Hand-written and short on purpose: a rule here changes ranking, the grocery list and what
"Cooked it" takes out of the kitchen, so each one should be something a cook would agree with.
Every name is in the form matching.canonical() produces.
"""

# Words that describe quality or preparation, not what to buy.
QUALIFIERS = frozenset(
    "fresh freshly organic boneless skinless kosher unsalted salted free-range extra virgin extra-virgin lean "
    "good quality finely coarsely roughly thinly thick thin low-sodium reduced-sodium unsweetened plain "
    "granulated all-purpose all purpose ripe uncooked leftover optional additional more bone-in skin-on cut thick-cut thin-sliced some "
    "very several average average-size average-sized mid-sized fair-sized smallish cleaned snipped torn loosely-packed packed "
    "room-temperature best-quality high-quality pure homemade regular mild sharp extra-sharp mature stale toasted fine "
    "low-fat full-fat reduced-fat fat-free nonfat salt-free lightly-salted half-salted".split()
)

SPELLINGS = {
    "chilli": "chili", "chilly": "chili", "chile": "chili", "chillies": "chili", "yoghurt": "yogurt", "tinned": "canned",
    "prawn": "shrimp", "aubergine": "eggplant", "courgette": "zucchini", "capsicum": "bell pepper",
    "scallion": "green onion", "mayo": "mayonnaise", "parmigiano": "parmesan", "parmigiano-reggiano": "parmesan",
    "parmiggiano-reggiano": "parmesan", "fettuccini": "fettuccine", "fettucine": "fettuccine", "fettucini": "fettuccine",
    "linguini": "linguine", "tumeric": "turmeric", "jalapeno": "jalapeño", "shitake": "shiitake",
}

ALIASES = {
    "coriander": "cilantro", "coriander leaf": "cilantro", "cilantro leaf": "cilantro",
    "parsley leaf": "parsley", "flat-leaf parsley": "parsley", "flat leaf parsley": "parsley",
    "italian parsley": "parsley", "basil leaf": "basil", "mint leaf": "mint", "spinach leaf": "spinach",
    "spring onion": "green onion", "garbanzo bean": "chickpea", "garbanzo": "chickpea", "chick pea": "chickpea",
    "beef mince": "ground beef", "pork mince": "ground pork", "lamb mince": "ground lamb",
    "ground chuck": "ground beef", "hamburger": "ground beef", "hamburger meat": "ground beef",
    "rocket": "arugula", "corn flour": "cornstarch", "cornflour": "cornstarch", "corn starch": "cornstarch",
    "double cream": "heavy cream", "whipping cream": "heavy cream", "heavy whipping cream": "heavy cream",
    "bicarbonate of soda": "baking soda", "garlic clove": "garlic", "clove garlic": "garlic",
    "clove of garlic": "garlic", "white sugar": "sugar", "caster sugar": "sugar", "castor sugar": "sugar",
    "icing sugar": "powdered sugar", "confectioners sugar": "powdered sugar", "confectioners' sugar": "powdered sugar",
    "white flour": "flour", "wheat flour": "flour", "sea salt": "salt", "table salt": "salt", "salt and pepper": "salt",
    "ground black pepper": "black pepper", "ground pepper": "black pepper", "pepper": "black pepper",
    "peppercorn": "black pepper", "black peppercorn": "black pepper", "cooking oil": "oil",
    "red bell pepper": "red bell pepper", "sweet pepper": "bell pepper", "sweet red pepper": "red bell pepper",
    "red pepper": "red bell pepper", "green pepper": "green bell pepper", "yellow pepper": "yellow bell pepper",
    "large egg": "egg", "whole egg": "egg", "chicken egg": "egg", "soya sauce": "soy sauce", "soy": "soy sauce",
    "chicken stock": "chicken broth", "beef stock": "beef broth", "vegetable stock": "vegetable broth",
    "canned chickpea": "chickpea", "streaky bacon": "bacon", "bacon strip": "bacon", "bacon slice": "bacon",
    "parmesan reggiano": "parmesan", "stick butter": "butter", "chicken part": "chicken piece", "joint of loin": "pork loin", "nước mắm": "fish sauce", "soft butter": "butter", "sweet butter": "butter",
    "sweet cream butter": "butter", "room temp butter": "butter", "powdered garlic": "garlic powder",
    "powdered ginger": "ginger powder", "creamy peanut butter": "peanut butter", "smooth peanut butter": "peanut butter",
    "pasta noodle": "pasta", "elbow pasta": "elbow macaroni", "bow tie pasta": "farfalle", "bow-tie pasta": "farfalle",
    "flat parsley": "parsley", "flat-leaved parsley": "parsley", "curly parsley": "parsley", "salmon fillet": "salmon", "celery stalk": "celery",
    "celery rib": "celery",
    "apple cider vinegar": "cider vinegar", "rice wine vinegar": "rice vinegar", "breadcrumb": "bread crumb",
    "vanilla": "vanilla extract", "vanilla essence": "vanilla extract", "cayenne": "cayenne pepper",
    "ground cayenne pepper": "cayenne pepper", "whole clove": "clove", "red chili powder": "chili powder",
    "green chili pepper": "green chili", "red chili pepper": "red chili",
    "chili": "chili pepper", "chicken bouillon": "chicken bouillon cube", "tomato puree": "tomato purée",
    "chicken breast half": "chicken breast", "ice cube": "ice", "superfine sugar": "sugar", "bleached flour": "flour", "ap flour": "flour",
    "plain yogurt": "yogurt", "red chili flake": "red pepper flake", "chili flake": "red pepper flake",
    "crushed red pepper flake": "red pepper flake", "grated parmesan": "parmesan", "sweet corn": "corn",
    "oat flake": "rolled oat", "ground garlic": "garlic powder", "soured cream": "sour cream", "ginger root": "ginger", "celery stick": "celery", "head cabbage": "cabbage",
}

# "Cheddar cheese" and "cheddar" are the same thing; "cream cheese" and "cream" are not.
NAMED_CHEESES = frozenset(
    "parmesan cheddar mozzarella feta ricotta gruyere romano pecorino provolone gouda brie camembert halloumi "
    "monterey jack mascarpone paneer".split()
)

# The general word and its kinds cover each other. Kinds of one thing do not: thighs are not breasts.
FAMILIES = {
    "chicken": [
        "chicken breast", "chicken thigh", "chicken leg", "chicken drumstick", "chicken wing", "whole chicken",
        "chicken piece", "chicken meat", "chicken tender", "chicken fillet", "chicken breast fillet",
        "chicken breast half", "chicken thigh fillet", "frying chicken",
    ],
    "beef": [
        "beef steak", "stewing beef", "stew beef", "beef stew meat", "beef chuck", "chuck roast", "beef brisket",
        "sirloin steak", "flank steak", "skirt steak", "round steak", "steak", "beef roast", "beef sirloin",
    ],
    "pork": ["pork chop", "pork shoulder", "pork loin", "pork tenderloin", "pork belly", "pork butt", "pork roast"],
    "lamb": ["lamb shoulder", "leg of lamb", "lamb chop", "lamb leg", "lamb shank"],
    "fish": ["cod", "tilapia", "haddock", "halibut", "white fish", "fish fillet", "white fish fillet", "catfish"],
    "onion": ["red onion", "white onion", "yellow onion", "brown onion", "sweet onion", "spanish onion"],
    "bell pepper": ["red bell pepper", "green bell pepper", "yellow bell pepper", "orange bell pepper"],
    "potato": [
        "russet potato", "red potato", "new potato", "baking potato", "white potato", "yukon gold potato",
        "waxy potato", "floury potato", "baby potato", "irish potato",
    ],
    "tomato": ["cherry tomato", "plum tomato", "roma tomato", "grape tomato", "vine tomato"],
    "canned tomato": ["canned crushed tomato", "canned diced tomato", "canned whole tomato"],
    "carrot": ["baby carrot"],
    "spinach": ["baby spinach", "frozen spinach"],
    "mushroom": [
        "button mushroom", "white mushroom", "cremini mushroom", "portobello mushroom", "shiitake mushroom",
        "brown mushroom", "chestnut mushroom",
    ],
    "cabbage": ["green cabbage", "white cabbage", "red cabbage", "savoy cabbage"],
    "lettuce": ["romaine lettuce", "iceberg lettuce", "leaf lettuce"],
    "apple": ["green apple", "red apple", "granny smith apple"],
    "rice": [
        "white rice", "basmati rice", "jasmine rice", "long grain rice", "long-grain rice", "brown rice",
        "long grain white rice", "long-grain white rice", "white basmati rice",
    ],
    "pasta": [
        "spaghetti", "penne", "macaroni", "elbow macaroni", "fusilli", "linguine", "fettuccine", "rigatoni",
        "farfalle", "tagliatelle", "ziti", "rotini", "bucatini", "pappardelle", "angel hair", "capellini", "dry pasta", "dried pasta",
    ],
    "cheese": ["cheddar", "mozzarella", "monterey jack", "swiss cheese", "american cheese", "gouda", "provolone"],
    "milk": ["whole milk", "skim milk", "skimmed milk", "semi-skimmed milk", "low-fat milk", "2% milk", "cow milk"],
    "yogurt": ["greek yogurt", "natural yogurt", "whole milk yogurt"],
    "bread": ["white bread", "bread slice", "sandwich bread", "whole wheat bread", "wholemeal bread"],
}

# One way only: a lemon gives you lemon juice, but juice is not a lemon.
GIVES = {
    "lemon": ["lemon juice", "lemon zest", "lemon wedge", "lemon rind"],
    "lime": ["lime juice", "lime zest", "lime wedge"],
    "orange": ["orange juice", "orange zest"],
    "egg": ["egg yolk", "egg white"],
    "olive oil": ["oil"],
    "vegetable oil": ["oil"],
    "canola oil": ["oil"],
    "sunflower oil": ["oil"],
}

# Things most kitchens always have, by the name people switch them on and off with. Dried herbs
# and spices are worked out from the two lists below; fresh herbs are not basics.
HERBS_AND_SPICES = "dried herbs and spices"
BASICS = {
    "salt and pepper": ["salt", "black pepper", "white pepper", "seasoning"],
    "cooking oil": [
        "oil", "vegetable oil", "canola oil", "sunflower oil", "corn oil", "nonstick cooking spray", "cooking spray"],
    "sugar": ["sugar"],
    "flour": ["flour"],
    "baking powder and soda": ["baking powder", "baking soda"],
    "cornstarch": ["cornstarch"],
    "vinegar": ["vinegar", "white vinegar"],
    HERBS_AND_SPICES: ["spice", "herb", "bay leaf"],
}
# Offered as basics too, but off until someone turns them on.
MORE_BASICS = ("butter", "olive oil", "garlic", "soy sauce")
SPICES = frozenset(
    ["allspice", "cardamom", "cayenne", "cayenne pepper", "chili flake", "chili powder", "cinnamon", "cinnamon stick", "clove",
     "coriander", "coriander seed", "cumin", "cumin seed", "curry powder", "garam masala", "garlic powder",
     "ginger powder", "italian seasoning", "mace", "mustard powder", "nutmeg", "onion powder", "paprika",
     "red pepper flake", "crushed red pepper", "smoked paprika", "sweet paprika", "turmeric", "turmeric powder",
     "ground ginger", "dry mustard", "mustard seed", "fenugreek seed", "caraway seed", "celery seed", "fennel seed",
     "cardamom seed", "mixed spice", "berbere spice blend", "lemon pepper", "garlic salt", "seasoned salt"]
)
DRIED_HERBS = frozenset(
    ["basil", "dill", "marjoram", "mint", "oregano", "parsley", "rosemary", "sage", "tarragon", "thyme", "cilantro"]
)
# Comes out of the tap, so it is always there and never on a shopping list.
WATER = "water"
