from fastapi import FastAPI, Request, Form, status, HTTPException, Query
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
import requests
import yaml
from pydantic import BaseModel
from typing import List, Optional, Dict
import logging
from datetime import datetime
from datetime import datetime
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="templates")

def timestamp_to_datetime(value):
    return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")

templates.env.filters["timestamp_to_datetime"] = timestamp_to_datetime

app = FastAPI()
templates = Jinja2Templates(directory="templates")

HARNESS_ACCOUNT_ID = "GPkYFi-SSEy0it1gqjmrdw"
HARNESS_API_KEY = "pat.GPkYFi-SSEy0it1gqjmrdw.689196d88844c224621bbdea.cltxDOuddJpbvaizGYZ3"
ORG_ID = "default"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class PipelineRunRequest(BaseModel):
    org: str
    project: str
    pipeline_identifier: str
    runtime_input_yaml: str

def datetimeformat(value, format="%Y-%m-%d %H:%M:%S"):
    if value is None:
        return "N/A"
    return value.strftime(format)

templates.env.filters['datetimeformat'] = datetimeformat

def timestamp_to_datetime(value):
    try:
        return datetime.utcfromtimestamp(value / 1000).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return "N/A"

templates.env.filters["timestamp_to_datetime"] = timestamp_to_datetime

def get_harness_headers(content_type="application/json"):
    return {
        "x-api-key": HARNESS_API_KEY,
        "Harness-Account": HARNESS_ACCOUNT_ID,
        "Content-Type": content_type
    }

def timestamp_to_datetime(value):
    try:
        # assuming value is a UNIX timestamp in milliseconds
        return datetime.utcfromtimestamp(value / 1000).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return "N/A"

templates.env.filters["timestamp_to_datetime"] = timestamp_to_datetime

def get_harness_headers(content_type="application/json"):
    return {
        "x-api-key": HARNESS_API_KEY,
        "Harness-Account": HARNESS_ACCOUNT_ID,
        "Content-Type": content_type
    }



@app.get("/", response_class=HTMLResponse)
def root_redirect():
    return RedirectResponse(url="/projects")

@app.get("/projects", response_class=HTMLResponse)
def list_projects(request: Request):
    url = f"https://app.harness.io/gateway/ng/api/projects?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
    headers = get_harness_headers()

    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        content = response.json()
        projects_data = content.get("data", {}).get("content", [])

        projects = [
            {
                "name": project["project"].get("name"),
                "identifier": project["project"].get("identifier")
            }
            for project in projects_data
        ]

        return templates.TemplateResponse("project_list.html", {
            "request": request,
            "projects": projects
        })

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching projects: {e}")
        return templates.TemplateResponse("project_list.html", {
            "request": request,
            "projects": [],
            "error": str(e)
        })

##create project 
@app.post("/create", response_class=HTMLResponse)
async def create_project(
    request: Request,
    name: str = Form(...),
    identifier: str = Form(...),
    description: str = Form(""),
    color: str = Form("#0063F7")
):
    url = f"https://app.harness.io/ng/api/projects?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": HARNESS_API_KEY
    }
    payload = {
        "project": {
            "orgIdentifier": ORG_ID,
            "identifier": identifier,
            "name": name,
            "color": color,
            "modules": ["CD"],
            "description": description,
            "tags": {
                "created_by": "fastapi"
            }
        }
    }

    response = requests.post(url, json=payload, headers=headers)

    if response.status_code in [200, 201]:
        message = f"✅ Project '{name}' created successfully!"
        success = True
        redirect_to = f"/projects/{identifier}/pipelines"  # Adjust if your route is different
    else:
        message = f"❌ Failed to create project: {response.text}"
        success = False
        redirect_to = None

    return templates.TemplateResponse("form.html", {
        "request": request,
        "message": message,
        "success": success,
        "redirect_to": redirect_to
    })



@app.get("/create", response_class=HTMLResponse)
async def get_create_form(request: Request):
    return templates.TemplateResponse("form.html", {"request": request})

@app.get("/projects/{project_id}/pipelines", response_class=HTMLResponse)
def list_pipelines(request: Request, project_id: str):
    pipelines_url = f"https://app.harness.io/v1/orgs/{ORG_ID}/projects/{project_id}/pipelines"
    executions_base_url = f"https://app.harness.io/pipeline/api/pipelines"
    headers = get_harness_headers()

    try:
        response = requests.get(pipelines_url, headers=headers, params={"page": 0, "limit": 20})
        response.raise_for_status()
        content = response.json()
        pipelines_data = content if isinstance(content, list) else content.get("data", {}).get("content", [])

        pipelines = []
        for p in pipelines_data:
            pipeline_name = p.get("name")
            pipeline_id = p.get("identifier")

            executions_url = (
                f"{executions_base_url}/{pipeline_id}/executions"
                f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
                f"&orgIdentifier={ORG_ID}"
                f"&projectIdentifier={project_id}"
                f"&page=0&limit=50"
            )

            exec_resp = requests.get(executions_url, headers=headers)
            if exec_resp.status_code != 200:
                total_exec = 0
                failure_count = 0
                last_success = None
            else:
                exec_data = exec_resp.json()
                executions = exec_data.get("data", {}).get("content", [])

                total_exec = len(executions)
                failure_count = sum(1 for e in executions if e.get("status") in ["Failed", "Aborted", "Errored"])

                successful_execs = [e for e in executions if e.get("status") == "Succeeded"]
                if successful_execs:
                    last_success_ts = max(e.get("endTs", 0) for e in successful_execs)
                    last_success = datetime.utcfromtimestamp(last_success_ts / 1000).strftime("%Y-%m-%d %H:%M:%S UTC")
                else:
                    last_success = "N/A"

            pipelines.append({
                "name": pipeline_name,
                "identifier": pipeline_id,
                "total_executions": total_exec,
                "failure_count": failure_count,
                "last_success_time": last_success,
            })

        return templates.TemplateResponse("pipeline_list.html", {
            "request": request,
            "project_id": project_id,
            "pipelines": pipelines
        })

    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching pipelines: {e}")
        return templates.TemplateResponse("pipeline_list.html", {
            "request": request,
            "project_id": project_id,
            "pipelines": [],
            "error": str(e)
        })

class ProjectUpdate(BaseModel):
    name: str
    color: Optional[str] = "#0063F7"
    description: Optional[str] = ""
    modules: Optional[List[str]] = ["CD"]
    tags: Optional[Dict[str, str]] = {}


@app.post("/projects/delete")
async def delete_project(identifier: str = Form(...)):
    url = f"https://app.harness.io/ng/api/projects/{identifier}?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
    headers = {
        "x-api-key": HARNESS_API_KEY,
        "If-Match": "*"
    }
    response = requests.delete(url, headers=headers)
    if response.status_code == 200:
        return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    else:
        raise HTTPException(status_code=response.status_code, detail=response.text)

@app.post("/projects/update")
async def update_project_post(
    identifier: str = Form(...),
    name: str = Form(...),
    color: str = Form("#0063F7"),
    description: str = Form("")
):
    update = ProjectUpdate(
        name=name,
        color=color,
        description=description,
        modules=["CD"],
        tags={}
    )
    url = f"https://app.harness.io/ng/api/projects/{identifier}?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": HARNESS_API_KEY,
        "If-Match": "*"
    }
    payload = {
        "project": {
            "orgIdentifier": ORG_ID,
            "identifier": identifier,
            "name": update.name,
            "color": update.color,
            "modules": update.modules,
            "description": update.description,
            "tags": update.tags
        }
    }
    response = requests.put(url, json=payload, headers=headers)
    if response.status_code in [200, 201]:
        return RedirectResponse(url=f"/projects/{identifier}/pipelines", status_code=status.HTTP_303_SEE_OTHER)
    else:
        raise HTTPException(status_code=response.status_code, detail=response.text)

@app.get("/projects/{project_id}/pipelines/create", response_class=HTMLResponse)
def pipeline_create_form(request: Request, project_id: str):
    return templates.TemplateResponse("pipeline_create.html", {
        "request": request,
        "project_id": project_id
    })

@app.post("/projects/{project_id}/pipelines/create", response_class=HTMLResponse)
def create_pipeline(
    request: Request,
    project_id: str,
    name: str = Form(...),
    identifier: str = Form(...),
    description: str = Form("")
):
    url = "https://app.harness.io/pipeline/api/pipelines/v2"

    pipeline_yaml = f"""pipeline:
  name: {name}
  identifier: {identifier}
  allowStageExecutions: false
  projectIdentifier: {project_id}
  orgIdentifier: {ORG_ID}
  tags: {{}}
  stages:
    - stage:
        name: Sample Stage
        identifier: Sample_Stage
        description: ""
        type: Approval
        spec:
          execution:
            steps:
              - step:
                  name: Approval Step
                  identifier: Approval_Step
                  type: HarnessApproval
                  timeout: 1d
                  spec:
                    approvalMessage: |-
                      Please review the following information
                      and approve the pipeline progression
                    includePipelineExecutionHistory: true
                    approvers:
                      minimumCount: 1
                      disallowPipelineExecutor: false
                      userGroups: <+input>
                    approverInputs: []
              - step:
                  type: ShellScript
                  name: ShellScript Step
                  identifier: ShellScript_Step
                  spec:
                    shell: Bash
                    onDelegate: true
                    source:
                      type: Inline
                      spec:
                        script: <+input>
                    environmentVariables: []
                    outputVariables: []
                    executionTarget: {{}}
                  timeout: 10m
        tags: {{}}
    - stage:
        name: Sample Deploy Stage
        identifier: Sample_Deploy_Stage
        description: ""
        type: Deployment
        spec:
          serviceConfig:
            serviceRef: <+input>
            serviceDefinition:
              spec:
                variables: []
              type: Kubernetes
          infrastructure:
            environmentRef: <+input>
            infrastructureDefinition:
              type: KubernetesDirect
              spec:
                connectorRef: <+input>
                namespace: <+input>
                releaseName: release-<+INFRA_KEY>
            allowSimultaneousDeployments: false
          execution:
            steps:
              - step:
                  name: Rollout Deployment
                  identifier: rolloutDeployment
                  type: K8sRollingDeploy
                  timeout: 10m
                  spec:
                    skipDryRun: false
            rollbackSteps:
              - step:
                  name: Rollback Rollout Deployment
                  identifier: rollbackRolloutDeployment
                  type: K8sRollingRollback
                  timeout: 10m
                  spec: {{}}
        tags: {{}}
        failureStrategies:
          - onFailure:
              errors:
                - AllErrors
              action:
                type: StageRollback
"""

    headers = {
        "x-api-key": HARNESS_API_KEY,
        "Content-Type": "application/yaml"
    }

    params = {
        "accountIdentifier": HARNESS_ACCOUNT_ID,
        "orgIdentifier": ORG_ID,
        "projectIdentifier": project_id,
        "branch": "string",
        "repoIdentifier": "string",
        "rootFolder": "string",
        "filePath": "string",
        "commitMsg": "string",
        "isNewBranch": "false",
        "baseBranch": "string",
        "connectorRef": "string",
        "storeType": "INLINE",
        "repoName": "string",
        "isHarnessCodeRepo": "true",
        "allowDynamicExecutions": "true",
        "public": "false"
    }

    try:
        logger.info(f"Creating pipeline '{name}' in project '{project_id}'")
        response = requests.post(url, headers=headers, params=params, data=pipeline_yaml)
        response.raise_for_status()
        logger.info(f"Pipeline creation response: {response.status_code} {response.text}")

        return RedirectResponse(url=f"/projects/{project_id}/pipelines", status_code=status.HTTP_303_SEE_OTHER)

    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to create pipeline: {e}")
        return templates.TemplateResponse("pipeline_create.html", {
            "request": request,
            "project_id": project_id,
            "error": f"Failed to create pipeline: {e}"
        })



# ✅ Delete pipeline
@app.delete("/projects/{project_id}/pipelines/{pipeline_id}/delete")
def delete_pipeline(request: Request, project_id: str, pipeline_id: str):
    url = (
        f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
        f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
        f"&orgIdentifier={ORG_ID}"
        f"&projectIdentifier={project_id}"
        "&branch=string"
        "&repoIdentifier=string"
        "&rootFolder=string"
        "&filePath=string"
        "&commitMsg=Delete+pipeline"
        "&lastObjectId=string"
    )
 
    headers = {
        "x-api-key": HARNESS_API_KEY,
        "If-Match": "string"  # TODO: Replace with valid ETag if required
    }
 
    try:
        response = requests.delete(url, headers=headers)
        response.raise_for_status()
        logger.info(f"Deleted pipeline '{pipeline_id}' successfully.")
 
        return RedirectResponse(url=f"/projects/{project_id}/pipelines", status_code=303)
 
    except requests.exceptions.RequestException as e:
        logger.error(f"Error deleting pipeline '{pipeline_id}': {e}")
        raise HTTPException(status_code=500, detail="Failed to delete pipeline")

@app.get("/projects/{project_id}/pipelines/{pipeline_id}", response_class=HTMLResponse)
def view_pipeline(request: Request, project_id: str, pipeline_id: str):
    url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
    params = {
        "accountIdentifier": HARNESS_ACCOUNT_ID,
        "orgIdentifier": ORG_ID,
        "projectIdentifier": project_id,
        "template_applied": "false"
    }
    headers = get_harness_headers()

    try:
        response = requests.get(url, headers=headers, params=params)
        response.raise_for_status()
        result = response.json()

        pipeline_yaml = result.get("data", {}).get("yamlPipeline", "")

        if not pipeline_yaml:
            raise ValueError("Pipeline YAML not found.")

        return templates.TemplateResponse("pipeline_view.html", {
            "request": request,
            "pipeline_yaml": pipeline_yaml,
            "project_id": project_id,
            "pipeline_id": pipeline_id
        })

    except (requests.exceptions.RequestException, ValueError) as e:
        logger.error(f"Error fetching pipeline '{pipeline_id}': {e}")
        return templates.TemplateResponse("pipeline_view.html", {
            "request": request,
            "error": f"Failed to fetch pipeline: {e}",
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "pipeline_yaml": ""
        })

@app.get("/projects/{project_id}/pipelines/{pipeline_id}/edit", response_class=HTMLResponse)
def pipeline_edit_form(request: Request, project_id: str, pipeline_id: str):
    url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
    headers = get_harness_headers()

    try:
        response = requests.get(url, headers=headers, params={
            "accountIdentifier": HARNESS_ACCOUNT_ID,
            "orgIdentifier": ORG_ID,
            "projectIdentifier": project_id
        })
        response.raise_for_status()
        data = response.json()
        pipeline_yaml = data.get("data", {}).get("yamlPipeline", "")
    except requests.exceptions.RequestException as e:
        pipeline_yaml = ""
        error = str(e)
        return templates.TemplateResponse("edit_pipeline.html", {
            "request": request,
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "pipeline_yaml": pipeline_yaml,
            "error": error
        })

    return templates.TemplateResponse("edit_pipeline.html", {
        "request": request,
        "project_id": project_id,
        "pipeline_id": pipeline_id,
        "pipeline_yaml": pipeline_yaml
    })

@app.post("/projects/{project_id}/pipelines/{pipeline_id}/edit", response_class=HTMLResponse)
def pipeline_edit_post(
    request: Request,
    project_id: str,
    pipeline_id: str,
    pipeline_yaml: str = Form(...)
):
    url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
    headers = {
        "x-api-key": HARNESS_API_KEY,
        "Content-Type": "application/yaml"
    }

    params = {
        "accountIdentifier": HARNESS_ACCOUNT_ID,
        "orgIdentifier": ORG_ID,
        "projectIdentifier": project_id,
        "branch": "string",
        "repoIdentifier": "string",
        "rootFolder": "string",
        "filePath": "string",
        "commitMsg": "Update pipeline",
        "isNewBranch": "false",
        "baseBranch": "string",
        "connectorRef": "string",
        "storeType": "INLINE",
        "repoName": "string",
        "isHarnessCodeRepo": "true",
        "allowDynamicExecutions": "true",
        "public": "false"
    }

    try:
        response = requests.put(url, headers=headers, params=params, data=pipeline_yaml)
        response.raise_for_status()
        return RedirectResponse(url=f"/projects/{project_id}/pipelines/{pipeline_id}", status_code=303)

    except requests.exceptions.RequestException as e:
        logger.error(f"Failed to update pipeline: {e}")
        return templates.TemplateResponse("edit_pipeline.html", {
            "request": request,
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "pipeline_yaml": pipeline_yaml,
            "error": f"Failed to update pipeline: {e}"
        })

DEFAULT_RUNTIME_INPUT_YAML = """pipeline:
  properties:
    ci:
      codebase:
        build:
          type: branch
          spec:
            branch: main
"""

execution_id =""

from fastapi import status
from fastapi.responses import RedirectResponse

from fastapi import status
@app.post("/projects/{project_id}/pipelines/{pipeline_id}/run")
def run_pipeline_post(
    request: Request,
    project_id: str,
    pipeline_id: str,
    runtime_input_yaml: str = Form(DEFAULT_RUNTIME_INPUT_YAML)
):
    trigger_url = (
        f"https://app.harness.io/gateway/pipeline/api/v1/orgs/{ORG_ID}/projects/"
        f"{project_id}/pipelines/{pipeline_id}/execute"
    )
    headers = get_harness_headers()
    payload = {"runtimeInputYaml": runtime_input_yaml or DEFAULT_RUNTIME_INPUT_YAML}

    try:
        resp = requests.post(trigger_url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

        execution_id = data.get("execution_details", {}).get("execution_id")
        print(f"Triggered execution ID: {execution_id}")

        if not execution_id:
            raise ValueError("Execution ID not found in response.")

    except Exception as e:
        return templates.TemplateResponse("pipeline_run.html", {
            "request": request,
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "runtime_input_yaml": runtime_input_yaml,
            "error": f"Failed to trigger pipeline: {str(e)}",
            "success": None,
        })

    # 🔁 Redirect and pass execution ID as a query param
    return RedirectResponse(
        url=f"/projects/{project_id}/pipelines/{pipeline_id}/run?execution_id={execution_id}",
        status_code=status.HTTP_303_SEE_OTHER
    )


import yaml  # make sure PyYAML is installed: pip install pyyaml

@app.get("/projects/{project_id}/pipelines/{pipeline_id}/run", response_class=HTMLResponse)
def pipeline_run_view(
    request: Request,
    project_id: str,
    pipeline_id: str,
    execution_id: str = Query(None),
    page: int = Query(0),
    size: int = Query(10),
    search_term: str = Query(""),
):
    if not execution_id:
        # ... same as before ...
        pass

    headers = {
        "x-api-key": HARNESS_API_KEY,
        "Content-Type": "application/json"
    }

    try:
        # Fetch execution details - same as before
        detail_url = (
            f"https://app.harness.io/pipeline/api/pipelines/execution/v2/{execution_id}"
            f"?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
            f"&projectIdentifier={project_id}&renderFullBottomGraph=true"
        )
        detail_resp = requests.get(detail_url, headers=headers)
        detail_resp.raise_for_status()
        detailed_execution_info = detail_resp.json()

        exec_data = detailed_execution_info.get("data", {})
        execution_summary = exec_data.get("pipelineExecutionSummary", {})

        execution_status = execution_summary.get("status")
        execution_name = execution_summary.get("name")
        plan_execution_id = execution_summary.get("planExecutionId")
        triggered_by = execution_summary.get("executionTriggerInfo", {}).get("triggeredBy", {}).get("identifier")

        failure_message = (
            execution_summary.get("failureInfo", {}).get("message") or
            execution_summary.get("executionErrorInfo", {}).get("message")
        )

        node_map = exec_data.get("layoutNodeMap", {}) or exec_data.get("executionGraph", {}).get("nodeMap", {})
        failed_nodes = []
        for node_id, node_info in node_map.items():
            if node_info.get("status", "").lower() == "failed":
                failed_nodes.append({
                    "node_id": node_id,
                    "name": node_info.get("name"),
                    "status": node_info.get("status"),
                    "failure_message": node_info.get("failureInfo", {}).get("message")
                })

        stages = []
        failed_stages = []
        successful_stages = []
        running_stages = []

        for node_id, node in node_map.items():
            if node.get("nodeGroup") == "STAGE":
                stage_name = node.get("name")
                status = node.get("status")
                failure_info = node.get("failureInfo") or node.get("failureInfoDTO")
                failure_message_stage = failure_info.get("message") if failure_info else None

                stage_info = {
                    "name": stage_name,
                    "status": status,
                    "failure_message": failure_message_stage
                }
                stages.append(stage_info)

                if status == "Failed":
                    failed_stages.append(stage_info)
                elif status == "Succeeded":
                    successful_stages.append(stage_info)
                elif status == "Running":
                    running_stages.append(stage_info)

        total_stages = len(stages)

        # Fetch pipeline YAML
        yaml_url = (
            f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"
            f"?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}&projectIdentifier={project_id}"
            f"&template_applied=false"
        )
        yaml_resp = requests.get(yaml_url, headers=headers)
        yaml_resp.raise_for_status()
        yaml_json = yaml_resp.json()

        pipeline_yaml = yaml_json.get("data", {}).get("yamlPipeline") or yaml_json.get("data", {}).get("yaml")

        # --- New: Parse the pipeline_yaml string into a Python dict ---
        pipeline_steps = []
        if pipeline_yaml:
            try:
                parsed_yaml = yaml.safe_load(pipeline_yaml)
                # Navigate to stages > steps
                # Structure: pipeline -> stages (list) -> stage -> spec -> execution -> steps (list)
                stages_list = parsed_yaml.get('pipeline', {}).get('stages', [])
                for stage_entry in stages_list:
                    stage = stage_entry.get('stage', {})
                    steps = stage.get('spec', {}).get('execution', {}).get('steps', [])
                    for step_entry in steps:
                        step = step_entry.get('step', {})
                        # Extract relevant info, e.g. name, type, identifier
                        pipeline_steps.append({
                            "name": step.get("name"),
                            "type": step.get("type"),
                            "identifier": step.get("identifier")
                        })
            except yaml.YAMLError:
                pipeline_steps = []
        else:
            pipeline_steps = []

    except requests.RequestException as e:
        # Return with error info
        return templates.TemplateResponse("pipeline_run.html", {
            "request": request,
            "error": f"API request failed: {str(e)}",
            "project_id": project_id,
            "pipeline_id": pipeline_id,
            "execution_id": execution_id,
            "detailed_execution": None,
            "execution_status": None,
            "execution_name": None,
            "plan_execution_id": None,
            "triggered_by": None,
            "failure_message": None,
            "failed_nodes": [],
            "pipeline_yaml": None,
            "pipeline_steps": [],
            "stages": [],
            "failed_stages": [],
            "successful_stages": [],
            "running_stages": [],
            "total_stages": 0,
            "page": page,
            "size": size,
            "search_term": search_term
        })

    return templates.TemplateResponse("pipeline_run.html", {
        "request": request,
        "project_id": project_id,
        "pipeline_id": pipeline_id,
        "execution_id": execution_id,
        "detailed_execution": detailed_execution_info,
        "execution_status": execution_status,
        "execution_name": execution_name,
        "plan_execution_id": plan_execution_id,
        "triggered_by": triggered_by,
        "failure_message": failure_message,
        "failed_nodes": failed_nodes,
        "pipeline_yaml": pipeline_yaml,
        "pipeline_steps": pipeline_steps,   # <-- pass steps to template
        "stages": stages,
        "failed_stages": failed_stages,
        "successful_stages": successful_stages,
        "running_stages": running_stages,
        "total_stages": total_stages,
        "error": None,
        "page": page,
        "size": size,
        "search_term": search_term
    })
