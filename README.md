### CTM (Compliance & Telemetry Mesh)

CTM is a local, privacy-focused security and telemetry suite designed to monitor enterprise compliance, enforce network boundaries, and track endpoint activity across decentralized corporate environments. Built specifically to operate on internal infrastructure or repurposed hardware without leaking sensitive records or violating HIPAA and 42 CFR Part 2 requirements, CTM acts as a zero-trust watchdog for modern administrative networks.

### What Does CTM Do?
In regulated environments—such as clinical healthcare, compliance documentation, and secure corporate workflows—maintaining strict boundary control and verifiable audit trails is mandatory.

## The Core Task: 
It evaluates local and network activity, tracking GPO block intercepts, unauthorized AI model access attempts, and compliance violations across decentralized site nodes.
## The Edge Security Suite: 
It deploys lightweight, modular background daemons (remote_devices/) across remote clinic nodes to quietly monitor endpoint security, maintain a 96-hour rolling SQLite buffer, and ship cryptographically hashed SHA-256 telemetry manifests back to the central hub.
## Why It Matters: 
It ensures organizational accountability, verifies compliance with documentation standards, and catches unverified AI-generated content or shadow-AI bypasses before they compromise official operational records.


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
* **Human Writing:** Humans write with natural variation, unexpected phrasing, and creative vocabulary. When an AI model reads human writing, it often gets "confused" because the human chose words the AI didn't anticipate. This results in **high perplexity**.
* **AI Writing:** AI models generate text by always picking the statistically most probable next token. Because they follow predictable mathematical patterns, another AI model reading that text isn't very surprised at all. It can easily guess what comes next. This results in **low perplexity**.

By measuring this "surprise" factor against a baseline model (such as [SmolLM2](https://huggingface.co/HuggingFaceTB/SmolLM2-135M)), the analyzer can mathematically differentiate between natural human variance and predictable machine generation.

---

## System Architecture & Why It Works

The system is engineered for local autonomy, combining a lightweight Python backend with a clean user interface and a modular edge-device framework:

* **Local Execution:** Unlike cloud-based detectors that send your sensitive data to third-party servers, this tool runs locally, ensuring complete data privacy and 42 CFR Part 2 alignment.
* **Deterministic Rules & Lorebooks:** It utilizes structured context files (like `hrt.json`) to adjust its scoring against known domain-specific phrasing, preventing false positives on standard administrative templates or billing shorthand.
* **Modular Security Extensions (`remote_devices/`):** Deploys lightweight edge nodes across remote clinics to quietly monitor endpoint security, log GPO block intercepts, maintain a 96-hour rolling SQLite buffer, and ship cryptographically hashed SHA-256 telemetry manifests back to the central hub.

---

## Implementing & Configuring Remote Security Extensions

To deploy and configure the remote telemetry and security extension suite on edge nodes (such as Lenovo M92p mini PCs across your remote facilities), follow these implementation guidelines:

### 1. Node Configuration (`node_config.conf`)
Each edge node uses a human-readable configuration file (`node_config.conf`) to define site boundaries and central hub routing without hardcoding variables into the source code. Create or populate this file in your `remote_devices/` directory:

```ini
[SiteSettings]
site = clinic_main
subnet = 192.168.1.0/24
domain_controller = DC-MAIN01.org.local
intune_connector = yes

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

---

### 2. Adding Custom Security Plugins
The extension suite features a dynamic plugin architecture (plugin_base.py). To add a new telemetry check (e.g., monitoring VPN attempts or GPO browser blocks):

Create a new Python script inside the remote_devices/plugins/ directory.

Inherit from EdgeSecurityPlugin and implement the required collect() method.

The core engine (extension_app.py) automatically discovers, loads, and executes your plugin on a scheduled loop, dynamically updating the local SQLite buffer (ai_violators.db).

### 3. Running the Edge Agent
To spin up the background telemetry service on a remote node:
```Bash
cd remote_devices/
python extension_app.py
---

To manually execute or schedule the daily cryptographic sync manifest (hashing the rolling 96-hour buffer and transmitting it securely to the central Perplexity database hub):
```Bash
python sync_agent.py
---

## **Maintenance & Long-Term Operations**
To ensure the system remains resilient, accurate, and nearly fully automated over time, follow the maintenance guidelines below.

Routine Maintenance Checklist
Dependency Updates: Periodically review requirements.txt and update local Python packages to patch security vulnerabilities:
```Bash
pip install --upgrade -r requirements.txt
---

## **2. Database Health:**
Monitor local database files (db.py and edge SQLite buffers) to ensure audit logs and 96-hour rolling violation windows are archiving correctly and disk space is conserved.

## 3. Lorebook Refinement:
Update **hrt.json** as organizational terminology evolves to ensure domain-specific jargon doesn't trigger false positives.

## **Disaster Recovery & Handoff Guide** ##

   If you are stepping away and handing maintenance over to another team member or administrator, follow these steps to get the system running from scratch on a new machine:

## 1. Clone and Setup Environment:
Ensure Python 3 is installed, clone the repository, and set up a virtual environment:
```Bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
---

## 2. Configure Environment Variables:
Review and configure the local .env file (and node_config.conf for edge nodes) to match local model paths and database endpoints.

## 3. Launch the Application:
Run the graphical interface or backend service:

```Bash
python app_gui.py






