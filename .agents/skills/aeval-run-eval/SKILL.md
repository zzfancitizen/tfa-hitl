---
name: aeval-run-eval
description: Run agent evaluation using the Aeval framework. Use when the user wants to execute evaluation tests on their agent, generate evaluation reports, and validate agent performance.
---
# Aeval Running
Executing agent evaluation testcases using the Aeval framework and generating evaluation reports.

## Prerequisites

Before running evaluation, ensure you have:

- **Aeval framework installed** - Virtual environment with Aeval dependencies set up
- **Agent configuration file** - `agent-config.yaml` with agent details
- **Test cases** - YAML files in the test cases directory
- **Environment file** - `.env` file with required credentials (if needed)

## 1: Verify Setup
Check for existing virtual environment and env file in workspace. If not found, run `aeval-set-up` skill first.
```bash
ls -la {workspace_path}/aeval/venv/bin/aeval || ls -la {workspace_path}/.venv/bin/aeval  # Virtual environment
cat {workspace_path}/aeval/configs/agent-config.yaml  # Agent config
ls {workspace_path}/aeval/testcases/*.yaml            # Test cases
cat {workspace_path}/aeval/configs/.env || cat {workspace_path}/app/.env.local  # Environment file
```

## 2: Collect Agent Configuration Values

Before verifying servers, ask the user to provide or confirm the following configuration values:

### Required Values

| Value | Description | Example |
|-------|-------------|---------|
| **Agent Base URL** | The base URL where the agent server is running | `http://localhost:5000` |
| **MLflow Tracking URI** | The URL where MLflow server is running | `http://localhost:3333` |
| **Experiment ID** | The MLflow experiment ID for tracking evaluation runs | `0` or `my-experiment` |

### Update Configuration

After receiving values from the user:
Update `agent-config.yaml` with the provided values:
```yaml
   # filepath: aeval/configs/agent-config.yaml
   agent_base_url: "{user_provided_agent_base_url}"
   mlflow_tracking_uri: "{user_provided_mlflow_tracking_uri}"
   experiment_id: "{user_provided_experiment_id}"
```

## 3: Verify Agent and MLflow Servers 
Before running evaluation, validate both servers are running and accessible.
```bash
# Check Agent Server
curl {agent_base_url}

# Check MLflow Server
curl {mlflow_tracking_uri}
```
**⚠️ Do NOT proceed to Step 3 if either server validation fails. Ask the user to check and start the server, then try again.**


## 4: Activate Virtual Environment

Open your terminal and navigate to the workspace, then activate the Aeval virtual environment:

```bash
# Navigate to  Absolute path to the project root where Aeval is set up
cd /Users/user/my-agent-project

# Activate virtual environment (macOS/Linux)
source aeval/venv/bin/activate

# Activate virtual environment (Windows)
aeval\venv\Scripts\activate
```

## 5: Lint Test Cases

Before running evaluation, lint the test cases to check for errors:

```bash
aeval lint "aeval/testcases"
```
### Lint Results Handling
| Result | Action |
|--------|--------|
| ✅ All test cases pass linting | Proceed to Step 6 |
| ⚠️ Some test cases have errors | Fix the errors, re-run lint,then proceed to Step 6 |
| ❌ All test cases fail linting | **TERMINATE** - Cannot proceed with evaluation |

## 6: Run Evaluation

```bash
aeval \
  --config="aeval/configs/agent-config.yaml" \
  --env-file="aeval/configs/.env" \
  run \
  --report-path="aeval/reports" \
  "aeval/testcases" \
  --include-html-report 
```

**Note**: All file paths are relative to your current terminal working directory. Ensure you're in the project root before running this command.

## 7: Monitor Evaluation Progress

While evaluation runs, monitor the logs.

Exit codes:
- `0` - Evaluation successful
- `1` - Evaluation failed

## 8: View Results
After successful evaluation, check and open the generated reports:

### Verify Evaluation Completed
```bash
# Check if reports were created
ls -la aeval/reports/
```
### Open Recently Generated Report in Web Browser
```bash
# macOS
open aeval/reports/aggregated-report.html

# Windows
start aeval/reports/aggregated-report.html
```

## 9: Deactivate Virtual Environment

```bash
deactivate
```

## 10. Inform User that Evaluation has Finished
