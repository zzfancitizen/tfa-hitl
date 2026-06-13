---
name: aeval-set-up
description: Sets up the agent evaluation framework, Aeval, which includes creating required files and installing packages.
---

# Aeval Set up 

Sets up aeval folder structure, installs dependencies, and creates config files for agent evaluation with Aeval.


# Step by step instructions


## 1. Create /aeval folder and its subdirectories
Create the folder, /aeval, on the same level as /app.
Create sub directories /aeval/configs, /aeval/reports, /aeval/testcases.
The folder structure should look like this:

```
./
├── README.md            # Project documentation
├── aeval/
    ├── configs/          
    ├── reports/          
    └── testcases/
```

## 2. Create Environment Variable file (if not exists in workspace)
Check for existing environment file in workspace (`app/.env.local`, `app/.env`, or root `.env` etc).
- **If found**: Use existing file, skip to step 3
- **If not found**: Copy static files as-is: `template/.env-template` to `aeval/configs/.env` and ask user to provide:
  - AI Core: Client ID, Client Secret, Auth URL, Base URL, Resource Group
  - Artifactory: User, Token

## 3. Install aeval package from SAP Artifactory

### a. Retrieve Artifactory user and token from environment variable file

### b. Create virtual environment to install aeval (if not exists in workspace)
Check for existing virtual environment (`.venv`, `venv`) in workspace.
- **If found**: Use existing venv, skip to step 3c
- **If not found**: Create in /aeval folder: 
```bash
    python -m venv venv
```
  ```
  ./
  ├── aeval/
      ├── configs/          
      ├── reports/          
      ├── testcases/          
      └── venv/
  ```

### c. Activate the virtual environment
To activate the virtual environment, navigate to the aeval folder (if not already there) and run the following command:

For macOS/Linux:
```bash
    source venv/bin/activate
```

For Windows:
```bash
    venv\Scripts\activate
```

This step ensures that all dependencies are installed in the isolated environment.

### d. Install python uv
Run this pip command to install uv
```bash
    pip install uv
```

Ensure that uv is installed by checking its version like so:
```bash
    uv --version
```

### e. Install aeval package using uv

Use the `ARTIFACTORY_USER` and `ARTIFACTORY_TOKEN` values from the env file to install the aeval package using uv:

```bash
    uv pip install sap-ai-agent-evaluation -i https://ARTIFACTORY_USER:ARTIFACTORY_TOKEN@common.repositories.cloud.sap/artifactory/api/pypi/agent-evaluation/simple --extra-index-url https://common.repositories.cloud.sap/artifactory/api/pypi/gaif-sg-agentic-ai-eval-metrics-pypi/simple --extra-index-url https://pypi.org/simple

```
Run the command to install aeval package.

## 6. Create agent-config.yaml

In aeval/configs folder, create agent-config.yaml with the template in `template/agent-config-template.yaml`.

## 7. Create 00_sample_test_case.yaml

In aeval/testcases folder, create 00_sample_test_case.yaml and its content should be an exact copy with `template/00_sample_test_case.yaml`.


## 8. Inform the user that eval has been set up

## 9. Next steps
- Use the aeval-run-eval skill to run aeval.