Markdown
### CTM (Compliance & Telemetry Mesh)

CTM is a local, privacy-focused security and telemetry suite designed to monitor compliance, enforce network boundaries, and track endpoint activity across decentralized environments. Built to operate on internal infrastructure or repurposed hardware without sending sensitive records to third-party services, CTM acts as a zero-trust watchdog for administrative and operational networks.

### What Does CTM Do?
In environments where maintaining strict boundary control and verifiable audit trails is essential, CTM provides structured visibility across local and remote nodes.

## The Core Task
It evaluates local and network activity, tracking GPO block intercepts, unauthorized AI model access attempts, and policy/compliance events across decentralized site nodes.

## The Edge Security Suite
It deploys lightweight, modular background daemons (`remote_devices/`) across remote nodes to monitor endpoint activity, maintain a 96-hour rolling SQLite buffer, and ship SHA-256 hashed telemetry manifests back to the central hub.

## Why It Matters
It supports operational accountability, verifies adherence to documentation and policy standards, and flags unverified AI-generated content or policy bypasses before they affect official records.

---

## How Does It Work? (For the Non-Technical Reader)

To understand how the analyzer works without getting bogged down in complex computer science, it helps to break down the core concepts:

### 1. What is a "Token"?
AI models don't read words the way humans do. Instead, they chop text up into tiny chunks called **tokens**.
* A token can be a whole word, part of a word (like a prefix or suffix), or even a single punctuation mark.
* For example, the word *"unbelievable"* might be split by the computer into three tokens: `un`, `believ`, and `able`.
* When people talk about "token counts," they are simply counting how many of these little text chunks are in your document.

### 2. The Concept of "Perplexity" (The Surprise Factor)
The analyzer's primary engine relies on a mathematical concept called **perplexity**.
* Think of perplexity as a measure of **how "surprised" a computer model is** when it reads a sentence.
* **Human Writing:** Humans write with natural variation, unexpected phrasing, and vocabulary. When an AI model reads human writing, it often gets "confused" because the human chose words the AI didn't anticipate. This results in **high perplexity**.
* **AI Writing:** AI models generate text by always picking the statistically most probable next token. Because they follow predictable mathematical patterns, another AI model reading that text isn't very surprised at all. It can easily guess what comes next. This results in **low perplexity**.

By measuring this "surprise" factor against a baseline model (such as [SmolLM2](https://huggingface.co/HuggingFaceTB/SmolLM2-135M)), the analyzer can measure differences between natural human variance and predictable machine generation.

---

## System Architecture & Why It Works

The system is engineered for local autonomy, combining a Python backend with a desktop interface and a modular edge-device framework:

* **Local Execution:** Runs locally on your own hardware or network rather than shipping sensitive payloads to external endpoints.
* **Deterministic Rules & Baselines:** Uses structured JSON baseline and signature files (such as `hrt.json` or `example.json`) to adjust scoring against known domain phrasing and reduce false positives on standard templates or shorthand.
* **Modular Security Extensions (`remote_devices/`):** Deploys lightweight edge nodes across remote sites to monitor endpoint activity, log policy/GPO block intercepts, maintain a 96-hour rolling SQLite buffer, and package SHA-256 hashed telemetry manifests for central ingestion.

## Commercial Licenses available by request. 

email jmcgehee@si-nexus.org or jmcgehee@zohomail.com
---

## Implementing & Configuring Remote Security Extensions

To deploy and configure the remote telemetry and security extension suite on edge nodes (such as mini PCs or repurposed workstations across remote sites), follow these setup steps:

### 1. Node Configuration (`node_config.conf`)
Each edge node uses a configuration file (`node_config.conf`) to define site settings and central hub routing without hardcoding values into the source code. Create or populate this file in your `remote_devices/` directory:

```ini
[SiteSettings]
site = site_alpha
subnet = 192.168.1.0/24
domain_controller = dc01.corp.local
mdm_connector = yes

[CentralEngine]
server_ip = 192.168.1.100
server_port = 8443
use_tls = yes
node_auth_token = change_this_to_a_secure_shared_secret_key

[SecurityAndAccess]
ssh = yes
web_gui = no
web_gui_port = 59056

[Telemetry]
buffer_retention_hours = 96
sync_cron = 23:00
2. Adding Custom Security Plugins
The extension suite uses a dynamic plugin architecture (plugin_base.py). To add a new telemetry check (such as monitoring VPN attempts or browser/GPO blocks):

Create a new Python script inside the remote_devices/plugins/ directory.

Inherit from EdgeSecurityPlugin and implement the collect() method.

The core engine (extension_app.py) discovers, loads, and runs your plugin on its polling loop, recording events into the local SQLite buffer (ai_violators.db).

3. Running the Edge Agent
To start the background telemetry service on a remote node:

Bash
cd remote_devices/
python extension_app.py
To run or schedule the telemetry manifest sync (hashing the rolling buffer and sending it to the central hub):

Bash
python sync_agent.py
Maintenance & Long-Term Operations
To keep the system reliable and easy to maintain over time:

Dependency Updates: Review requirements.txt periodically and update packages in your environment when needed:

Bash
pip install --upgrade -r requirements.txt
Database Health: Monitor database storage (db.py and local edge SQLite buffers) to ensure audit records and rolling retention windows stay clean and disk space remains healthy.

Baseline & Signature Refinement: Update your baseline JSON files (hrt.json or example.json) as terminology evolves so domain-specific phrasing doesn't cause unnecessary false positives.

Disaster Recovery & Handoff Guide
To set up the application on a fresh machine or hand off maintenance:

1. Clone and Set Up Environment
Ensure Python 3 is installed, clone the repository, and create a virtual environment:

Bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
2. Configure Environment Variables
Copy .env.example to .env (and configure node_config.conf for edge nodes) to set your database connection, baseline file, and model settings.

3. Launch the Application
Start the backend API or desktop interface:

Bash
python app_gui.py ```

_________________________________________________________________________________________________________________________________



