"""Dictionary-based skill detection (deterministic, no AI needed).

Each canonical skill maps to the aliases that may appear in text. Extend freely.
"""

import re
from functools import lru_cache

SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    # Languages
    "Python": ("python",), "Java": ("java",), "JavaScript": ("javascript", "js", "es6"),
    "TypeScript": ("typescript",), "Go": ("golang",), "Rust": ("rust",), "C": (),
    "C++": ("c++", "cpp"), "C#": ("c#", "csharp"), "Kotlin": ("kotlin",), "Swift": ("swift",),
    "Scala": ("scala",), "Ruby": ("ruby",), "PHP": ("php",), "R": (), "Dart": ("dart",),
    "SQL": ("sql",), "Bash": ("bash", "shell scripting"), "PowerShell": ("powershell",),
    # Backend frameworks
    "FastAPI": ("fastapi",), "Django": ("django",), "Flask": ("flask",), "Spring Boot": ("spring boot",),
    "Spring": ("spring framework",), "Node.js": ("node.js", "nodejs", "node js"), "Express.js": ("express.js", "expressjs"),
    "NestJS": ("nestjs",), ".NET": (".net", "dotnet", "asp.net"), "Ruby on Rails": ("ruby on rails", "rails"),
    "Laravel": ("laravel",), "GraphQL": ("graphql",), "gRPC": ("grpc",), "REST APIs": ("rest api", "restful", "rest apis"),
    "Microservices": ("microservices", "microservice"), "Celery": ("celery",), "SQLAlchemy": ("sqlalchemy",),
    "Pydantic": ("pydantic",), "Hibernate": ("hibernate",),
    # Frontend
    "Angular": ("angular",), "React": ("react", "react.js", "reactjs"), "Vue.js": ("vue", "vue.js", "vuejs"),
    "Next.js": ("next.js", "nextjs"), "HTML": ("html", "html5"), "CSS": ("css", "css3"), "Tailwind CSS": ("tailwind",),
    "Redux": ("redux",), "RxJS": ("rxjs",), "jQuery": ("jquery",), "Bootstrap": ("bootstrap",),
    "Angular Material": ("angular material",),
    # Data stores
    "PostgreSQL": ("postgresql", "postgres"), "MySQL": ("mysql",), "SQLite": ("sqlite",), "MongoDB": ("mongodb", "mongo"),
    "Redis": ("redis",), "Elasticsearch": ("elasticsearch", "elastic search"), "Cassandra": ("cassandra",),
    "DynamoDB": ("dynamodb",), "Oracle": ("oracle db", "oracle database", "pl/sql"), "SQL Server": ("sql server", "mssql"),
    "Snowflake": ("snowflake",), "BigQuery": ("bigquery",), "pgvector": ("pgvector",),
    # Cloud & DevOps
    "AWS": ("aws", "amazon web services"), "Azure": ("azure",), "GCP": ("gcp", "google cloud"),
    "Docker": ("docker",), "Kubernetes": ("kubernetes", "k8s"), "Terraform": ("terraform",), "Ansible": ("ansible",),
    "Jenkins": ("jenkins",), "GitHub Actions": ("github actions",), "GitLab CI": ("gitlab ci", "gitlab-ci"),
    "CI/CD": ("ci/cd", "ci cd"), "Linux": ("linux",), "Nginx": ("nginx",), "Git": ("git",),
    "AWS Lambda": ("lambda",), "Amazon S3": ("s3",), "Amazon EC2": ("ec2",), "Helm": ("helm",),
    "Prometheus": ("prometheus",), "Grafana": ("grafana",),
    # Messaging
    "Kafka": ("kafka",), "RabbitMQ": ("rabbitmq",), "Amazon SQS": ("sqs",),
    # Data / ML / AI
    "Pandas": ("pandas",), "NumPy": ("numpy",), "Scikit-learn": ("scikit-learn", "sklearn"),
    "TensorFlow": ("tensorflow",), "PyTorch": ("pytorch",), "Machine Learning": ("machine learning",),
    "Deep Learning": ("deep learning",), "NLP": ("nlp", "natural language processing"), "LLMs": ("llm", "llms"),
    "OpenAI API": ("openai",), "LangChain": ("langchain",), "Spark": ("spark", "pyspark"), "Airflow": ("airflow",),
    "Power BI": ("power bi",), "Tableau": ("tableau",), "Excel": ("excel",),
    # Testing & tooling
    "Pytest": ("pytest",), "JUnit": ("junit",), "Selenium": ("selenium",), "Playwright": ("playwright",),
    "Cypress": ("cypress",), "Jest": ("jest",), "Postman": ("postman",), "Jira": ("jira",),
    # Practices
    "Agile": ("agile", "scrum"), "System Design": ("system design",), "Data Structures": ("data structures",),
    "OOP": ("oop", "object oriented programming", "object-oriented"),
}

_BOUNDARY_CHARS = r"A-Za-z0-9+#"

# Canonical names that are also ordinary English words / company names. In free text only their
# unambiguous aliases count ("golang", "spring boot"); they are still accepted in explicit skill lists.
AMBIGUOUS_CANONICAL = {"Go", "C", "R", "Spring", "Swift", "Dart", "Rust", "Oracle", "Excel"}


@lru_cache
def _patterns() -> list[tuple[str, re.Pattern[str]]]:
    compiled: list[tuple[str, re.Pattern[str]]] = []
    for canonical, aliases in SKILL_ALIASES.items():
        terms = set(aliases) if canonical in AMBIGUOUS_CANONICAL else {canonical.lower(), *aliases}
        terms = {t for t in terms if len(t) > 1}
        if not terms:
            continue
        alternation = "|".join(sorted((re.escape(t) for t in terms), key=len, reverse=True))
        compiled.append(
            (canonical, re.compile(rf"(?<![{_BOUNDARY_CHARS}])(?:{alternation})(?![{_BOUNDARY_CHARS}])", re.I))
        )
    return compiled


def canonical_skill(name: str) -> str:
    """Map an alias to its canonical name when known, otherwise return the cleaned input."""
    cleaned = name.strip()
    low = cleaned.lower()
    for canonical, aliases in SKILL_ALIASES.items():
        if low == canonical.lower() or low in aliases:
            return canonical
    return cleaned


def find_skills(text: str) -> list[str]:
    """Return canonical skills mentioned in the text, in order of first appearance."""
    hits: list[tuple[int, str]] = []
    for canonical, pattern in _patterns():
        match = pattern.search(text)
        if match:
            hits.append((match.start(), canonical))
    return [name for _, name in sorted(hits)]


def mentioned_in(term: str, text: str) -> bool:
    """True if the term (or a known alias of it) appears in the text."""
    canonical = canonical_skill(term)
    candidates = {term.strip().lower(), canonical.lower(), *SKILL_ALIASES.get(canonical, ())}
    low = text.lower()
    for candidate in candidates:
        if not candidate:
            continue
        if re.search(rf"(?<![{_BOUNDARY_CHARS}]){re.escape(candidate)}(?![{_BOUNDARY_CHARS}])", low):
            return True
    return False
