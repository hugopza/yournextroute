"""Hand-curated skill alias table (our own work) and a text scanner.

Canonical name -> aliases. Matching is case-insensitive on whole tokens;
ambiguous one-letter names (C, R, Go) are deliberately not matched bare.
"""

import re
import unicodedata

SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "JavaScript": ("javascript", "js", "ecmascript", "es6"),
    "TypeScript": ("typescript", "ts"),
    "Python": ("python", "python3"),
    "Java": ("java",),
    "Kotlin": ("kotlin",),
    "Swift": ("swift",),
    "C#": ("c#", "csharp", "c sharp"),
    "C++": ("c++", "cpp"),
    ".NET": (".net", "dotnet", "asp.net", ".net core"),
    "Go": ("golang", "go lang"),
    "Rust": ("rust",),
    "Ruby": ("ruby",),
    "Ruby on Rails": ("rails", "ruby on rails", "ror"),
    "PHP": ("php",),
    "Laravel": ("laravel",),
    "Scala": ("scala",),
    "Elixir": ("elixir",),
    "React": ("react", "react.js", "reactjs"),
    "React Native": ("react native",),
    "Next.js": ("next.js", "nextjs", "next js"),
    "Vue": ("vue", "vue.js", "vuejs"),
    "Angular": ("angular", "angularjs", "angular.js"),
    "Svelte": ("svelte", "sveltekit"),
    "Node.js": ("node.js", "nodejs", "node js", "node"),
    "Express": ("express.js", "expressjs"),
    "NestJS": ("nestjs", "nest.js"),
    "Django": ("django",),
    "Flask": ("flask",),
    "FastAPI": ("fastapi", "fast api"),
    "Spring": ("spring boot", "springboot", "spring framework"),
    "HTML": ("html", "html5"),
    "CSS": ("css", "css3"),
    "Sass": ("sass", "scss"),
    "Tailwind CSS": ("tailwind", "tailwindcss", "tailwind css"),
    "GraphQL": ("graphql",),
    "REST APIs": ("rest", "restful", "rest api", "rest apis", "restful api"),
    "gRPC": ("grpc",),
    "PostgreSQL": ("postgresql", "postgres", "psql"),
    "MySQL": ("mysql", "mariadb"),
    "SQL": ("sql",),
    "SQLite": ("sqlite",),
    "MongoDB": ("mongodb", "mongo"),
    "Redis": ("redis",),
    "Elasticsearch": ("elasticsearch", "elastic search", "opensearch"),
    "Kafka": ("kafka", "apache kafka"),
    "RabbitMQ": ("rabbitmq",),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s", "kube"),
    "Terraform": ("terraform",),
    "Ansible": ("ansible",),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure", "microsoft azure"),
    "GCP": ("gcp", "google cloud", "google cloud platform"),
    "Linux": ("linux", "unix"),
    "Git": ("git", "github", "gitlab"),
    "CI/CD": ("ci/cd", "cicd", "ci cd", "continuous integration", "github actions"),
    "Jenkins": ("jenkins",),
    "Bash": ("bash", "shell scripting"),
    "Prometheus": ("prometheus",),
    "Grafana": ("grafana",),
    "Pandas": ("pandas",),
    "NumPy": ("numpy",),
    "Machine Learning": ("machine learning", "ml"),
    "Deep Learning": ("deep learning",),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
    "Spark": ("spark", "pyspark", "apache spark"),
    "Airflow": ("airflow", "apache airflow"),
    "dbt": ("dbt",),
    "Snowflake": ("snowflake",),
    "Tableau": ("tableau",),
    "Power BI": ("power bi", "powerbi"),
    "Excel": ("excel",),
    "Jest": ("jest",),
    "Pytest": ("pytest",),
    "Cypress": ("cypress",),
    "Playwright": ("playwright",),
    "Selenium": ("selenium",),
    "Agile": ("agile", "scrum", "kanban"),
    "Microservices": ("microservices", "micro-services", "microservice"),
    "Android": ("android",),
    "iOS": ("ios",),
    "Figma": ("figma",),
    "Webpack": ("webpack",),
    "Vite": ("vite",),
    "Redux": ("redux",),
    "OAuth": ("oauth", "oauth2", "openid"),
}

# Skills close enough to count as a half match.
RELATED_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"Django", "Flask", "FastAPI"}),
    frozenset({"React", "Vue", "Angular", "Svelte", "Next.js"}),
    frozenset({"PostgreSQL", "MySQL", "SQL", "SQLite"}),
    frozenset({"AWS", "Azure", "GCP"}),
    frozenset({"Docker", "Kubernetes"}),
    frozenset({"JavaScript", "TypeScript", "Node.js"}),
    frozenset({"Java", "Kotlin", "Spring"}),
    frozenset({"Jest", "Pytest", "Cypress", "Playwright", "Selenium"}),
    frozenset({"Kafka", "RabbitMQ"}),
)


def fold(text: str) -> str:
    """Lower-case and strip accents."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


_LOOKUP: dict[str, str] = {}
for _canonical, _names in SKILL_ALIASES.items():
    if _canonical != "Go":  # bare "go" is an English word
        _LOOKUP[fold(_canonical)] = _canonical
    for _name in _names:
        _LOOKUP[fold(_name)] = _canonical

_PATTERN = re.compile(
    r"(?<![\w+#])("
    + "|".join(re.escape(a) for a in sorted(_LOOKUP, key=len, reverse=True))
    + r")(?![\w+#])"
)


def canonical_skill(name: str) -> str | None:
    """Canonical form of one skill label, or None when unknown."""
    return _LOOKUP.get(" ".join(fold(name).split()))


def canonicalize(name: str) -> str:
    """Canonical form, falling back to the trimmed original label."""
    return canonical_skill(name) or " ".join(name.split())


def find_skills(text: str) -> list[tuple[str, int, int]]:
    """Canonical skills found in free text with their (start, end) span.

    ``fold`` can change string length for exotic characters, so spans are only
    used for short evidence windows on the folded text; callers pass the
    already-folded text when they need exact offsets.
    """
    found: list[tuple[str, int, int]] = []
    for m in _PATTERN.finditer(text):
        canonical = _LOOKUP[m.group(1)]
        found.append((canonical, m.start(1), m.end(1)))
    return found


def are_related(a: str, b: str) -> bool:
    return any(a in g and b in g for g in RELATED_GROUPS)
