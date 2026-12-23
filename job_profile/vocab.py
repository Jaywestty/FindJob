"""Built-in vocabularies for turning a CV into a JobTool profile.

This is linguistic/job-market infrastructure (like the stopword list in
job_ingest/language.py), not anyone's personal preferences: the CV picks
WHICH entries apply, and everything generated from it lands in the user's
own profile.yaml / config.local.yaml where it can be edited freely.

- ROLE_FAMILIES: one entry per kind of job. ``detect`` phrases are counted
  in the CV to rank families; the winning families supply the profile's
  target_roles, the ingest filter's role keywords and the JobSpy search
  terms. Optional ``boards`` options map a family to the categories /
  slug keywords its regional boards should crawl (written to
  config.local.yaml during onboarding).
- SKILLS: canonical skill name -> extra spellings; matched whole-word.
- COUNTRY_GROUPS: country -> broad area, used for remote-eligibility terms
  ("EMEA", "LATAM", ...) and for which regional job boards to enable.
"""
from __future__ import annotations

from typing import Any

ROLE_FAMILIES: dict[str, dict[str, Any]] = {
    "backend": {
        "target_roles": ["Backend Engineer", "Backend Developer",
                         "Python Developer"],
        "filter_keywords": ["backend", "back-end", "back end",
                            "api engineer", "server-side", "python",
                            "django", "fastapi", "golang", "node.js",
                            "java developer", "platform engineer"],
        "search_terms": ["backend engineer", "python developer"],
        "detect": ["backend", "back-end", "rest api", "apis", "microservices",
                   "django", "fastapi", "flask", "spring boot", "express",
                   "server-side", "postgresql", "database design"],
    },
    "frontend": {
        "target_roles": ["Frontend Engineer", "Frontend Developer",
                         "React Developer"],
        "filter_keywords": ["frontend", "front-end", "front end", "react",
                            "vue", "angular", "ui engineer", "web developer"],
        "search_terms": ["frontend developer", "react developer"],
        "detect": ["frontend", "front-end", "react", "vue", "angular",
                   "css", "html", "tailwind", "next.js", "redux", "ui"],
    },
    "fullstack": {
        "target_roles": ["Full Stack Engineer", "Full Stack Developer"],
        "filter_keywords": ["full stack", "full-stack", "fullstack"],
        "search_terms": ["full stack developer"],
        "detect": ["full stack", "full-stack", "fullstack", "mern", "mean"],
    },
    "mobile": {
        "target_roles": ["Mobile Engineer", "Android Developer",
                         "iOS Developer"],
        "filter_keywords": ["mobile", "android", "ios", "flutter",
                            "react native", "kotlin", "swift"],
        "search_terms": ["mobile developer"],
        "detect": ["android", "ios", "flutter", "react native", "kotlin",
                   "swift", "mobile app", "jetpack compose", "swiftui"],
    },
    "data_engineering": {
        "target_roles": ["Data Engineer", "Analytics Engineer"],
        "filter_keywords": ["data engineer", "analytics engineer", "etl",
                            "data platform", "big data"],
        "search_terms": ["data engineer"],
        "detect": ["etl", "elt", "airflow", "spark", "dbt", "kafka",
                   "data pipeline", "data warehouse", "snowflake",
                   "bigquery", "redshift", "data engineer"],
    },
    "data_analysis": {
        "target_roles": ["Data Analyst", "Business Intelligence Analyst"],
        "filter_keywords": ["data analyst", "business intelligence",
                            "bi analyst", "analytics", "reporting analyst"],
        "search_terms": ["data analyst"],
        "detect": ["power bi", "tableau", "excel", "looker", "dashboards",
                   "data analysis", "data analyst", "reporting", "kpi"],
    },
    "data_entry": {
        "target_roles": ["Data Entry Clerk", "Data Entry Specialist",
                         "Records Clerk"],
        "filter_keywords": ["data entry", "data capturer", "data capture",
                            "records clerk", "records officer", "clerical",
                            "administrative assistant", "admin assistant",
                            "office assistant", "typing", "invoice clerk",
                            "document control"],
        "search_terms": ["data entry clerk", "data entry"],
        "detect": ["data entry", "typing", "10-key", "data capture",
                   "records", "filing", "invoices", "spreadsheet",
                   "accuracy", "attention to detail", "clerical",
                   "administrative assistant", "word processing"],
    },
    "data_science": {
        "target_roles": ["Data Scientist"],
        "filter_keywords": ["data scientist", "data science",
                            "machine learning", "statistician"],
        "search_terms": ["data scientist"],
        "detect": ["data scientist", "data science", "statistics",
                   "regression", "pandas", "scikit-learn", "xgboost",
                   "forecasting", "a/b testing", "jupyter"],
    },
    "ai_ml": {
        "target_roles": ["ML Engineer", "AI Engineer", "AI/ML Engineer"],
        "filter_keywords": ["machine learning", "ml engineer", "ai engineer",
                            "nlp", "computer vision", "llm", "deep learning",
                            "mlops", "genai", "generative ai"],
        "search_terms": ["machine learning engineer", "ai engineer"],
        "detect": ["machine learning", "deep learning", "pytorch",
                   "tensorflow", "llm", "rag", "nlp", "computer vision",
                   "transformers", "hugging face", "mlops", "langchain",
                   "fine-tuning", "embeddings", "generative ai"],
    },
    "devops": {
        "target_roles": ["DevOps Engineer", "Site Reliability Engineer",
                         "Cloud Engineer"],
        "filter_keywords": ["devops", "sre", "site reliability", "cloud engineer",
                            "infrastructure engineer", "platform engineer"],
        "search_terms": ["devops engineer", "cloud engineer"],
        "detect": ["devops", "kubernetes", "terraform", "ci/cd", "docker",
                   "aws", "azure", "gcp", "ansible", "helm", "sre",
                   "prometheus", "infrastructure as code"],
    },
    "qa": {
        "target_roles": ["QA Engineer", "Test Automation Engineer"],
        "filter_keywords": ["qa", "quality assurance", "test automation",
                            "sdet", "tester"],
        "search_terms": ["qa engineer"],
        "detect": ["qa", "quality assurance", "selenium", "cypress",
                   "playwright", "test automation", "manual testing", "sdet"],
    },
    "security": {
        "target_roles": ["Security Engineer", "Cybersecurity Analyst"],
        "filter_keywords": ["security engineer", "cybersecurity",
                            "cyber security", "appsec", "soc analyst",
                            "penetration tester"],
        "search_terms": ["security engineer"],
        "detect": ["cybersecurity", "penetration testing", "siem", "soc",
                   "owasp", "vulnerability", "incident response", "iam"],
    },
    "design": {
        "target_roles": ["Product Designer", "UI/UX Designer"],
        "filter_keywords": ["product designer", "ux designer", "ui designer",
                            "ui/ux", "ux/ui", "interaction designer"],
        "search_terms": ["product designer"],
        "detect": ["figma", "user research", "wireframes", "prototyping",
                   "ux", "design system", "usability"],
    },
    "product": {
        "target_roles": ["Product Manager", "Technical Product Manager"],
        "filter_keywords": ["product manager", "product owner"],
        "search_terms": ["product manager"],
        "detect": ["product manager", "product owner", "roadmap",
                   "stakeholders", "user stories", "go-to-market"],
    },
    "civil_structural": {
        "target_roles": ["Civil Engineer", "Structural Engineer",
                         "Site Engineer", "Resident Engineer",
                         "Civil/Structural Engineer"],
        "filter_keywords": ["civil", "civil engineer", "structural",
                            "structural engineer", "site engineer",
                            "resident engineer", "building engineer",
                            "highway engineer", "geotechnical", "drainage",
                            "foundation", "piling", "reinforced concrete",
                            "steel structure", "road construction", "bridge",
                            "water engineer"],
        "search_terms": ["civil engineer", "structural engineer",
                         "site engineer"],
        "detect": ["civil engineer", "civil engineering",
                   "structural engineer", "structural engineering",
                   "structural analysis", "structural design",
                   "structural drawings", "structural steel",
                   "reinforced concrete", "steel structure",
                   "steel structures", "concrete design",
                   "concrete technology", "site supervision", "site engineer",
                   "resident engineer", "autocad", "civil 3d", "staad",
                   "etabs", "revit", "sap2000", "geotechnical",
                   "soil mechanics", "foundation design", "piling",
                   "drainage", "road construction", "highway", "earthworks",
                   "bill of quantities", "boq", "boqs", "quantity surveying",
                   "surveying", "total station", "site inspection",
                   "construction supervision", "project supervision"],
        "boards": {
            "jobberman": {
                "categories": ["building-architecture",
                               "engineering-technology",
                               "product-project-management",
                               "quality-control-assurance"],
            },
            "myjobmag": {
                "slug_keywords": ["civil", "structural", "engineer", "site",
                                  "construction", "building", "drainage",
                                  "road", "highway", "geotechnical", "water",
                                  "piling", "concrete", "surveyor"],
            },
            "hotnigerianjobs": {
                "slug_keywords": ["civil", "structural", "engineer", "site",
                                  "construction", "building", "drainage",
                                  "road", "highway", "geotechnical", "water",
                                  "piling", "concrete", "surveyor"],
            },
        },
    },
    "construction_pm": {
        "target_roles": ["Construction Project Manager",
                         "Construction Manager", "Site Manager",
                         "Site Supervisor", "Project Engineer"],
        "filter_keywords": ["construction project", "construction manager",
                            "construction engineer", "construction supervisor",
                            "construction coordinator", "construction site",
                            "site manager", "site supervisor", "site agent",
                            "site engineer", "site management",
                            "project engineer", "contracts manager"],
        "search_terms": ["construction project manager",
                         "construction manager", "site manager"],
        "detect": ["construction project manager", "construction manager",
                   "construction management", "construction project",
                   "construction engineer", "site manager",
                   "site supervisor", "site agent", "site supervision",
                   "site coordination", "site engineer", "project engineer",
                   "contract administration", "contracts management",
                   "construction planning", "project planning",
                   "cost control", "building construction",
                   "project management"],
        "boards": {
            "jobberman": {
                "categories": ["building-architecture",
                               "product-project-management",
                               "engineering-technology"],
            },
            "myjobmag": {
                "slug_keywords": ["construction", "site", "building",
                                  "contract", "project", "facility"],
            },
            "hotnigerianjobs": {
                "slug_keywords": ["construction", "site", "building",
                                  "contract", "project", "facility"],
            },
        },
    },
    "quantity_surveying": {
        "target_roles": ["Quantity Surveyor", "Senior Quantity Surveyor",
                         "Cost Engineer", "Cost Estimator"],
        "filter_keywords": ["quantity surveyor", "quantity surveying",
                            "quantity survey", "cost engineer",
                            "cost estimator", "bill of quantities", "boq",
                            "cost estimation", "cost planning",
                            "contracts administrator"],
        "search_terms": ["quantity surveyor", "cost engineer"],
        "detect": ["quantity surveyor", "quantity surveying",
                   "bill of quantities", "boq", "boqs", "cost estimation",
                   "cost estimates", "cost planning", "cost control",
                   "contract administration", "contracts administration",
                   "tendering", "rate analysis", "measurement of works",
                   "valuation", "estimating"],
        "boards": {
            "jobberman": {
                "categories": ["building-architecture",
                               "engineering-technology",
                               "product-project-management",
                               "quality-control-assurance"],
            },
            "myjobmag": {
                "slug_keywords": ["quantity", "surveyor", "cost",
                                  "estimator", "contract", "valuation",
                                  "tender", "procurement"],
            },
            "hotnigerianjobs": {
                "slug_keywords": ["quantity", "surveyor", "cost",
                                  "estimator", "contract", "valuation",
                                  "tender", "procurement"],
            },
        },
    },
}

# canonical -> other spellings (all matched case-insensitively, whole-word)
SKILLS: dict[str, list[str]] = {
    "Python": [], "Java": [], "JavaScript": ["js"], "TypeScript": ["ts"],
    "Go": ["golang"], "Rust": [], "C++": ["cpp"], "C#": ["csharp"],
    "Ruby": [], "PHP": [], "Kotlin": [], "Swift": [], "Scala": [], "R": [],
    "SQL": [], "Dart": [], "Elixir": [], "Bash": ["shell scripting"],
    "Django": [], "FastAPI": [], "Flask": [], "Spring Boot": ["spring"],
    "Node.js": ["nodejs", "node"], "Express": ["express.js"],
    "NestJS": [], "Laravel": [], "Ruby on Rails": ["rails"], ".NET": ["dotnet"],
    "GraphQL": [], "REST": ["rest api", "restful"], "gRPC": [],
    "React": ["react.js", "reactjs"], "Next.js": ["nextjs"],
    "Vue": ["vue.js", "vuejs"], "Angular": [], "Svelte": [],
    "Tailwind CSS": ["tailwind"], "HTML": [], "CSS": [], "Redux": [],
    "React Native": [], "Flutter": [], "SwiftUI": [], "Jetpack Compose": [],
    "PostgreSQL": ["postgres"], "MySQL": [], "MongoDB": ["mongo"],
    "Redis": [], "SQLite": [], "Elasticsearch": [], "OpenSearch": [],
    "DynamoDB": [], "Supabase": [], "Firebase": [], "Snowflake": [],
    "BigQuery": [], "Redshift": [],
    "AWS": ["amazon web services"], "Azure": [], "GCP": ["google cloud"],
    "Docker": [], "Kubernetes": ["k8s"], "Terraform": [], "Ansible": [],
    "CI/CD": ["github actions", "gitlab ci", "jenkins"], "Linux": [],
    "Kafka": [], "RabbitMQ": [], "Airflow": [], "Spark": ["pyspark"],
    "dbt": [], "Pandas": [], "NumPy": [], "scikit-learn": ["sklearn"],
    "XGBoost": [], "PyTorch": [], "TensorFlow": [], "Keras": [],
    "Hugging Face": ["huggingface", "transformers"], "LangChain": [],
    "LlamaIndex": [], "LLM": ["llms", "large language models"],
    "RAG": ["retrieval augmented generation", "retrieval-augmented generation"],
    "NLP": ["natural language processing"], "Computer Vision": ["opencv"],
    "MLflow": [], "MLOps": [], "Prompt Engineering": [],
    "Power BI": [], "Tableau": [], "Looker": [], "Excel": [],
    "Microsoft Word": ["ms word", "word processing"],
    "Microsoft Office": ["ms office", "microsoft 365", "office 365"],
    "Google Sheets": [], "Typing": ["typing speed", "wpm", "touch typing"],
    "10-Key": ["10 key", "ten key", "numpad"], "Data Entry": [],
    "CRM": ["salesforce", "hubspot"], "QuickBooks": [],
    "Data Validation": ["data verification", "data cleaning"],
    "Records Management": ["filing system", "file management"],
    "Selenium": [], "Cypress": [], "Playwright": [], "Jest": [],
    "Pytest": [], "Figma": [], "Git": [], "Microservices": [],
    # Civil / structural / construction
    "AutoCAD": ["auto cad"], "Civil 3D": ["civil3d"],
    "STAAD.Pro": ["staad pro", "staad"], "ETABS": [],
    "Revit": ["autodesk revit"], "SAP2000": ["sap 2000"],
    "Tekla": ["tekla structures"], "Prokon": [], "Navisworks": [],
    "SketchUp": ["sketch up"], "Primavera P6": ["primavera"],
    "Microsoft Project": ["ms project"],
    "Structural Analysis": [], "Structural Design": [],
    "Reinforced Concrete": ["concrete design", "concrete technology"],
    "Steel Structures": ["steel structure", "structural steel"],
    "Geotechnical Engineering": ["geotechnical", "soil mechanics"],
    "Highway Engineering": ["road construction", "pavement design"],
    "Quantity Surveying": ["bill of quantities", "bill of quantity", "boq",
                           "boqs"],
    "Cost Estimation": ["cost estimates", "cost estimation", "costing"],
    "Site Supervision": ["site supervision", "site management",
                         "construction supervision"],
    "Surveying": ["land surveying", "topographic survey", "total station"],
    "HSE": ["health and safety", "health, safety and environment",
            "safety management"],
    "Project Management": [],
}

# Area per country (lowercase names as JobSpy spells them).
COUNTRY_GROUPS: dict[str, str] = {
    **{c: "africa" for c in (
        "nigeria", "ghana", "kenya", "south africa", "egypt", "morocco",
        "rwanda", "uganda", "tanzania", "ethiopia", "senegal", "tunisia")},
    **{c: "europe" for c in (
        "uk", "united kingdom", "ireland", "germany", "france", "spain",
        "portugal", "italy", "netherlands", "belgium", "luxembourg",
        "switzerland", "austria", "poland", "czech republic", "czechia",
        "slovakia", "hungary", "romania", "bulgaria", "greece", "croatia",
        "slovenia", "estonia", "latvia", "lithuania", "malta", "cyprus",
        "ukraine", "türkiye", "turkey", "sweden", "norway", "denmark",
        "finland", "iceland", "serbia")},
    **{c: "middle_east" for c in (
        "united arab emirates", "uae", "saudi arabia", "qatar", "kuwait",
        "bahrain", "oman", "israel", "jordan", "lebanon")},
    **{c: "north_america" for c in ("usa", "us", "united states", "canada")},
    **{c: "latin_america" for c in (
        "mexico", "brazil", "argentina", "chile", "colombia", "peru",
        "ecuador", "uruguay", "venezuela", "costa rica", "panama")},
    **{c: "asia_pacific" for c in (
        "india", "pakistan", "bangladesh", "sri lanka", "china", "hong kong",
        "taiwan", "japan", "south korea", "singapore", "malaysia",
        "indonesia", "philippines", "thailand", "vietnam", "australia",
        "new zealand")},
}

# Remote-eligibility words that include someone living in each area.
AREA_WORLDWIDE_TERMS: dict[str, list[str]] = {
    "africa": ["africa", "emea"],
    "europe": ["europe", "emea", "eu"],
    "middle_east": ["middle east", "mena", "emea"],
    "north_america": ["north america", "americas"],
    "latin_america": ["latam", "latin america", "americas"],
    "asia_pacific": ["apac", "asia"],
}

# Country-specific job boards in job_ingest/sources, by country.
REGIONAL_SOURCES: dict[str, list[str]] = {
    "nigeria": ["jobberman", "myjobmag", "hotnigerianjobs"],
    "sweden": ["nordictechjobs", "englishjobs"],
}

# Languages the language gate knows how to block (config.yaml
# language_gate.languages); a CV that shows the person speaks one
# un-blocks it.
GATE_LANGUAGES = ["german", "swedish", "dutch", "french"]
LANGUAGE_NATIVE_NAMES = {"german": ["deutsch"], "swedish": ["svenska"],
                         "dutch": ["nederlands"], "french": ["français",
                                                             "francais"]}
