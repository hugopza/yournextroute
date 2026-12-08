"""Hand-curated technology alias table (our own work, no licence issue;
see docs/research/AI_MATCHING_CV.md §1.7) and keyword extraction.

``find_skills(text)`` returns the canonical skills mentioned in a text.
Aliases are matched on token boundaries that understand ``+``, ``#`` and
``.`` (``C++``, ``C#``, ``Node.js``); ``Java`` never matches inside
``JavaScript``. A few ambiguous short names (``Go``, ``Rust``...) are
matched case-sensitively only.
"""

import re
import unicodedata
from collections import Counter
from functools import lru_cache

# canonical -> aliases (lower-case unless listed in CASE_SENSITIVE)
SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    # languages
    "Python": ("python", "python3"),
    "JavaScript": ("javascript", "js", "ecmascript", "es6"),
    "TypeScript": ("typescript", "ts"),
    "Java": ("java",),
    "Kotlin": ("kotlin",),
    "Scala": ("scala",),
    "C++": ("c++", "cpp"),
    "C#": ("c#", "csharp", "c sharp"),
    "Go": ("golang",),
    "Rust": ("rust",),
    "Ruby": ("ruby",),
    "PHP": ("php",),
    "Swift": ("swift",),
    "Objective-C": ("objective-c", "objc"),
    "Dart": ("dart",),
    "Elixir": ("elixir",),
    "Haskell": ("haskell",),
    "Perl": ("perl",),
    "Bash": ("bash", "shell scripting", "shell"),
    "PowerShell": ("powershell",),
    "SQL": ("sql",),
    "HTML": ("html", "html5"),
    "CSS": ("css", "css3"),
    "Sass": ("sass", "scss"),
    "MATLAB": ("matlab",),
    "R": (),
    "Solidity": ("solidity",),
    # frontend
    "React": ("react", "react.js", "reactjs"),
    "React Native": ("react native",),
    "Next.js": ("next.js", "nextjs"),
    "Vue.js": ("vue", "vue.js", "vuejs"),
    "Nuxt": ("nuxt", "nuxt.js"),
    "Angular": ("angular", "angularjs", "angular.js"),
    "Svelte": ("svelte", "sveltekit"),
    "Redux": ("redux",),
    "Tailwind CSS": ("tailwind", "tailwindcss", "tailwind css"),
    "Bootstrap": ("bootstrap",),
    "jQuery": ("jquery",),
    "Vite": ("vite",),
    "Webpack": ("webpack",),
    "Flutter": ("flutter",),
    # backend
    "Node.js": ("node", "node.js", "nodejs"),
    "Express": ("express", "express.js", "expressjs"),
    "NestJS": ("nestjs", "nest.js"),
    "Django": ("django",),
    "Flask": ("flask",),
    "FastAPI": ("fastapi",),
    "Spring": ("spring", "spring boot", "springboot"),
    "Ruby on Rails": ("rails", "ruby on rails", "ror"),
    "Laravel": ("laravel",),
    ".NET": (".net", "dotnet", "asp.net", ".net core"),
    "GraphQL": ("graphql",),
    "REST": ("rest", "restful", "rest api", "rest apis"),
    "gRPC": ("grpc",),
    "SQLAlchemy": ("sqlalchemy",),
    "Celery": ("celery",),
    "Pydantic": ("pydantic",),
    # data stores
    "PostgreSQL": ("postgres", "postgresql", "psql"),
    "MySQL": ("mysql",),
    "MariaDB": ("mariadb",),
    "SQLite": ("sqlite",),
    "MongoDB": ("mongodb", "mongo"),
    "Redis": ("redis",),
    "Elasticsearch": ("elasticsearch", "elastic search", "opensearch"),
    "Cassandra": ("cassandra",),
    "DynamoDB": ("dynamodb",),
    "Oracle Database": ("oracle db", "oracle database"),
    "SQL Server": ("sql server", "mssql"),
    "Snowflake": ("snowflake",),
    "BigQuery": ("bigquery",),
    "Kafka": ("kafka", "apache kafka"),
    "RabbitMQ": ("rabbitmq",),
    # cloud / devops
    "AWS": ("aws", "amazon web services"),
    "GCP": ("gcp", "google cloud", "google cloud platform"),
    "Azure": ("azure", "microsoft azure"),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"),
    "Terraform": ("terraform",),
    "Ansible": ("ansible",),
    "Linux": ("linux",),
    "Git": ("git",),
    "GitHub Actions": ("github actions",),
    "GitLab CI": ("gitlab ci", "gitlab-ci"),
    "Jenkins": ("jenkins",),
    "CI/CD": ("ci/cd", "cicd", "continuous integration", "continuous delivery"),
    "Nginx": ("nginx",),
    "Serverless": ("serverless",),
    "Lambda": ("aws lambda",),
    "Microservices": ("microservices", "microservice"),
    # data / ML
    "Pandas": ("pandas",),
    "NumPy": ("numpy",),
    "scikit-learn": ("scikit-learn", "sklearn", "scikit learn"),
    "TensorFlow": ("tensorflow",),
    "PyTorch": ("pytorch",),
    "Machine Learning": ("machine learning", "ml"),
    "Deep Learning": ("deep learning",),
    "NLP": ("nlp", "natural language processing"),
    "LLM": ("llm", "llms", "large language models"),
    "Spark": ("spark", "apache spark", "pyspark"),
    "Airflow": ("airflow", "apache airflow"),
    "dbt": ("dbt",),
    "Power BI": ("power bi", "powerbi"),
    "Tableau": ("tableau",),
    "Excel": ("excel",),
    # testing / practice
    "pytest": ("pytest",),
    "Jest": ("jest",),
    "Vitest": ("vitest",),
    "Cypress": ("cypress",),
    "Playwright": ("playwright",),
    "Selenium": ("selenium",),
    "TDD": ("tdd", "test-driven development", "test driven development"),
    "Agile": ("agile",),
    "Scrum": ("scrum",),
    "Jira": ("jira",),
    "Figma": ("figma",),
    "OAuth": ("oauth", "oauth2"),
    "WebSockets": ("websocket", "websockets"),
    "Unity": ("unity",),
}

# Short or common words: matched only with this exact capitalisation.
CASE_SENSITIVE: dict[str, tuple[str, ...]] = {
    "Go": ("Go",),
    "R": ("R",),
    "Rust": ("Rust",),
    "Swift": ("Swift",),
    "Dart": ("Dart",),
    "Spring": ("Spring", "Spring Boot"),
    "Express": ("Express", "Express.js"),
    "Unity": ("Unity",),
    "Excel": ("Excel",),
    "Agile": ("Agile",),
    "REST": ("REST", "RESTful", "REST API", "REST APIs"),
    "Spark": ("Spark",),
    "Snowflake": ("Snowflake",),
    "Lambda": ("AWS Lambda", "Lambda"),
    "Node.js": ("Node", "Node.js", "NodeJS"),
    "Git": ("Git",),
    "Bash": ("Bash",),
}
# Aliases removed from the case-insensitive list because they are common
# English words; they remain available case-sensitively above.
_COMMON_WORDS = {
    "go", "rust", "swift", "dart", "spring", "express", "unity", "excel",
    "agile", "shell", "rest", "spark", "snowflake", "node", "git", "bash",
    "ts", "ml", "ror", "express.js",
}  # fmt: skip

# Not inside a word, and not a suffix such as the ".js" of "React.js".
_BOUNDARY_L = r"(?<![\w+#])(?<!\w\.)"
_BOUNDARY_R = r"(?![\w+#]|\.[A-Za-z])"


def fold(text: str) -> str:
    """Lower-case, accent-free text for matching."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[str, re.Pattern[str]]]:
    out: list[tuple[str, re.Pattern[str]]] = []
    for canonical, aliases in SKILL_ALIASES.items():
        names = {a for a in aliases if a not in _COMMON_WORDS}
        if canonical.casefold() not in _COMMON_WORDS and len(canonical) > 1:
            names.add(canonical.casefold())
        if names:
            alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
            out.append(
                (canonical, re.compile(f"{_BOUNDARY_L}(?:{alt}){_BOUNDARY_R}", re.I))
            )
    for canonical, aliases in CASE_SENSITIVE.items():
        if not aliases or canonical not in SKILL_ALIASES:
            continue
        alt = "|".join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
        out.append((canonical, re.compile(f"{_BOUNDARY_L}(?:{alt}){_BOUNDARY_R}")))
    return out


def count_skills(text: str) -> Counter[str]:
    """Canonical skill -> number of mentions in ``text``."""
    counts: Counter[str] = Counter()
    if not text:
        return counts
    normalized = unicodedata.normalize("NFKC", text)
    for canonical, pattern in _patterns():
        n = len(pattern.findall(normalized))
        if n:
            counts[canonical] += n
    return counts


def find_skills(text: str) -> set[str]:
    return set(count_skills(text))


def canonicalize(name: str) -> str | None:
    """Canonical name of a skill label (``"Postgres"`` -> ``"PostgreSQL"``)."""
    found = count_skills(name)
    if len(found) == 1:
        return next(iter(found))
    key = fold(name).strip()
    for canonical, aliases in SKILL_ALIASES.items():
        if key == canonical.casefold() or key in aliases:
            return canonical
    return None
