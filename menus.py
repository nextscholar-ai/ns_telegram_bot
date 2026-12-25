MENUS = {
    "root": {
        "title": "Choose a topic to explore (or just type your question):",
        "rows": [
            [("Math", "menu:math"), ("Science", "menu:science")],
            [("English", "menu:english"), ("Reset Mode", "mode:clear")],
        ],
    },
    "math": {
        "title": "Math — pick a subtopic or type a question:",
        "rows": [
            [("Fractions", "pick:math:fractions"), ("Algebra", "pick:math:algebra")],
            [("⬅ Back", "menu:root")],
        ],
    },
    "science": {
        "title": "Science — pick a subtopic or type a question:",
        "rows": [
            [("Motion", "pick:science:motion"), ("Electricity", "pick:science:electricity")],
            [("⬅ Back", "menu:root")],
        ],
    },
    "english": {
        "title": "English — pick a subtopic or type a question:",
        "rows": [
            [("Grammar", "pick:english:grammar"), ("Vocabulary", "pick:english:vocab")],
            [("⬅ Back", "menu:root")],
        ],
    },
}