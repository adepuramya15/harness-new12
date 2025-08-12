from flask import Flask, request, render_template, redirect, url_for, jsonify, abort
import requests
from datetime import datetime
import logging
 
app = Flask(__name__)
 
HARNESS_ACCOUNT_ID = "wFgqu04YQWKpjlzWiWvpmA"
HARNESS_API_KEY = "pat.wFgqu04YQWKpjlzWiWvpmA.6890831b8844c2246218e31e.mlsxgzr3EphvlV23EfZR"
ORG_ID = "default"
 
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
 
def get_harness_headers(content_type="application/json"):
    return {
        "x-api-key": HARNESS_API_KEY,
        "Harness-Account": HARNESS_ACCOUNT_ID,
        "Content-Type": content_type
    }
 
def timestamp_to_datetime(value):
    try:
        return datetime.utcfromtimestamp(value / 1000).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return "N/A"
 
@app.template_filter('timestamp_to_datetime')
def timestamp_filter(value):
    return timestamp_to_datetime(value)
 
@app.route("/")
def root_redirect():
    return redirect(url_for('list_projects'))
 
@app.route("/projects")
def list_projects():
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
        return render_template("project_list.html", projects=projects)
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching projects: {e}")
        return render_template("project_list.html", projects=[], error=str(e))
 
@app.route("/create", methods=["GET", "POST"])
def create_project():
    if request.method == "POST":
        name = request.form.get("name")
        identifier = request.form.get("identifier")
        description = request.form.get("description", "")
        color = request.form.get("color", "#0063F7")
 
        url = f"https://app.harness.io/ng/api/projects?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
        headers = get_harness_headers()
        payload = {
            "project": {
                "orgIdentifier": ORG_ID,
                "identifier": identifier,
                "name": name,
                "color": color,
                "modules": ["CD"],
                "description": description,
                "tags": {
                    "created_by": "flask"
                }
            }
        }
 
        response = requests.post(url, json=payload, headers=headers)
        if response.status_code in [200, 201]:
            message = f"✅ Project '{name}' created successfully!"
            success = True
            redirect_to = url_for('list_pipelines', project_id=identifier)
        else:
            message = f"❌ Failed to create project: {response.text}"
            success = False
            redirect_to = None
 
        return render_template("form.html", message=message, success=success, redirect_to=redirect_to)
    else:
        return render_template("form.html")
 
@app.route("/projects/<project_id>/pipelines")
def list_pipelines(project_id):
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
 
        return render_template("pipeline_list.html", project_id=project_id, pipelines=pipelines)
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching pipelines: {e}")
        return render_template("pipeline_list.html", project_id=project_id, pipelines=[], error=str(e))
 
@app.route("/projects/delete", methods=["POST"])
def delete_project():
    identifier = request.form.get("identifier")
    if not identifier:
        abort(400, "Project identifier is required")
 
    url = f"https://app.harness.io/ng/api/projects/{identifier}?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}"
    headers = {
        "x-api-key": HARNESS_API_KEY,
        "If-Match": "*"
    }
    response = requests.delete(url, headers=headers)
    if response.status_code == 200:
        return redirect(url_for('root_redirect'))
    else:
        abort(response.status_code, response.text)
 
@app.route("/projects/update", methods=["POST"])
def update_project_post():
    identifier = request.form.get("identifier")
    name = request.form.get("name")
    color = request.form.get("color", "#0063F7")
    description = request.form.get("description", "")
 
    if not identifier or not name:
        abort(400, "Project identifier and name are required")
 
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
            "name": name,
            "color": color,
            "modules": ["CD"],
            "description": description,
            "tags": {}
        }
    }
    response = requests.put(url, json=payload, headers=headers)
    if response.status_code in [200, 201]:
        return redirect(url_for('list_pipelines', project_id=identifier))
    else:
        abort(response.status_code, response.text)
 
@app.route("/projects/<project_id>/pipelines/create")
def pipeline_create_form(project_id):
    return render_template("pipeline_create.html", project_id=project_id)
 
@app.route("/projects/<project_id>/pipelines/create", methods=["GET", "POST"])

def create_pipeline(project_id):

    if request.method == "POST":

        name = request.form.get("name")

        identifier = request.form.get("identifier")

        description = request.form.get("description", "")
 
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
 
        url = "https://app.harness.io/pipeline/api/pipelines/v2"
 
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
 
            return redirect(url_for('list_pipelines', project_id=project_id))

        except requests.exceptions.RequestException as e:

            logger.error(f"Failed to create pipeline: {e}")

            return render_template("pipeline_create.html", project_id=project_id, error=f"Failed to create pipeline: {e}")

    else:

        return render_template("pipeline_create.html", project_id=project_id)
 
# REPO_ID = "your_repo_id"
# ROOT_FOLDER = "your_root_folder"
# FILE_PATH = "your_file_path"
# IF_MATCH = "*"

@app.route("/projects/<project_id>/pipelines/update", methods=["POST", "GET"])
def update_pipeline_name(project_id):
    pipeline_id = request.form.get("pipeline_id")
    new_name = request.form.get("new_name")
    print(project_id)
    print(pipeline_id)

    if not pipeline_id or not new_name:
        abort(400, "Pipeline ID and new name are required")

    # 1. Fetch current pipeline YAML
    get_url = (
        f"https://app.harness.io/pipeline/api/pipelines/v2/{pipeline_id}"
        f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
        f"&orgIdentifier={ORG_ID}"
        f"&projectIdentifier={project_id}"
        f"&branch=main"
    )
    get_headers = {
        "x-api-key": HARNESS_API_KEY,
        "Accept": "application/yaml"
    }

    get_resp = requests.get(get_url, headers=get_headers)
    print(get_resp)
    if get_resp.status_code != 200:
        abort(get_resp.status_code, f"Fetch error: {get_resp.text}")

    try:
        pipeline_yaml_str = get_resp.text
        pipeline_dict = yaml.safe_load(pipeline_yaml_str)
        if "pipeline" not in pipeline_dict:
            abort(400, "Missing 'pipeline' key in YAML")
    except Exception as e:
        abort(400, f"Invalid YAML structure: {e}")

    # 2. Update the pipeline name
    pipeline_dict["pipeline"]["name"] = new_name

    # 3. Convert back to YAML
    updated_yaml = yaml.dump(pipeline_dict)
    print("****")
    print(updated_yaml)
    print("****")


    # 4. PUT updated YAML back to Harness
    put_url = (
        f"https://app.harness.io/pipeline/api/pipelines/v2/{pipeline_id}"
        f"?accountIdentifier={HARNESS_ACCOUNT_ID}"
        f"&orgIdentifier={ORG_ID}"
        f"&projectIdentifier={project_id}"
        f"&branch=main"
        f"&repoIdentifier={REPO_ID}"
        f"&rootFolder={ROOT_FOLDER}"
        f"&filePath={FILE_PATH}"
        f"&commitMsg=Update+pipeline+name"
        f"&isNewBranch=false"
        f"&isHarnessCodeRepo=true"
        f"&allowDynamicExecutions=true"
        f"&public=false"
    )
    put_headers = {
        "x-api-key": HARNESS_API_KEY,
        "Content-Type": "application/yaml",
        "If-Match": IF_MATCH
    }

    put_resp = requests.put(put_url, headers=put_headers, data=updated_yaml)
    if put_resp.status_code not in [200, 201]:
        abort(put_resp.status_code, f"Update failed: {put_resp.text}")

    # Redirect or return success message
    return redirect(url_for("list_pipelines", project_id=project_id))  # define this route elsewhere





@app.route("/projects/<project_id>/pipelines/<pipeline_id>/delete", methods=["POST"])

def delete_pipeline(project_id, pipeline_id):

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

        "If-Match": "*"  # Replace with a valid ETag if necessary

    }
 
    try:

        response = requests.delete(url, headers=headers)

        response.raise_for_status()

        logger.info(f"Deleted pipeline '{pipeline_id}' successfully.")

        return redirect(url_for('list_pipelines', project_id=project_id))

    except requests.exceptions.RequestException as e:

        logger.error(f"Error deleting pipeline '{pipeline_id}': {e}")

        abort(500, "Failed to delete pipeline")
 
@app.route("/projects/<project_id>/pipelines/<pipeline_id>")

def view_pipeline(project_id, pipeline_id):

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
 
        return render_template("pipeline_view.html", pipeline_yaml=pipeline_yaml, project_id=project_id, pipeline_id=pipeline_id)

    except (requests.exceptions.RequestException, ValueError) as e:

        logger.error(f"Error fetching pipeline '{pipeline_id}': {e}")

        return render_template("pipeline_view.html", error=f"Failed to fetch pipeline: {e}", pipeline_yaml="", project_id=project_id, pipeline_id=pipeline_id)

@app.route("/projects/<project_id>/pipelines/<pipeline_id>/edit", methods=["GET", "POST"])

def pipeline_edit(project_id, pipeline_id):

    if request.method == "GET":

        url = f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"

        headers = get_harness_headers()

        params = {

            "accountIdentifier": HARNESS_ACCOUNT_ID,

            "orgIdentifier": ORG_ID,

            "projectIdentifier": project_id

        }

        try:

            response = requests.get(url, headers=headers, params=params)

            response.raise_for_status()

            data = response.json()

            pipeline_yaml = data.get("data", {}).get("yamlPipeline", "")

            error = None

        except requests.exceptions.RequestException as e:

            pipeline_yaml = ""

            error = str(e)

        return render_template("edit_pipeline.html",

                               project_id=project_id,

                               pipeline_id=pipeline_id,

                               pipeline_yaml=pipeline_yaml,

                               error=error)

    else:

        # POST method - update pipeline YAML

        pipeline_yaml = request.form.get("pipeline_yaml")

        if not pipeline_yaml:

            return render_template("edit_pipeline.html",

                                   project_id=project_id,

                                   pipeline_id=pipeline_id,

                                   pipeline_yaml="",

                                   error="Pipeline YAML content is required")
 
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

            return redirect(url_for("view_pipeline_run", project_id=project_id, pipeline_id=pipeline_id))

        except requests.exceptions.RequestException as e:

            logger.error(f"Failed to update pipeline: {e}")

            return render_template("edit_pipeline.html",

                                   project_id=project_id,

                                   pipeline_id=pipeline_id,

                                   pipeline_yaml=pipeline_yaml,

                                   error=f"Failed to update pipeline: {e}")
 
DEFAULT_RUNTIME_INPUT_YAML = """pipeline:

  properties:

    ci:

      codebase:

        build:

          type: branch

          spec:

            branch: main

"""
 
@app.route("/projects/<project_id>/pipelines/<pipeline_id>/run", methods=["GET", "POST"])

def pipeline_run(project_id, pipeline_id):

    if request.method == "POST":

        runtime_input_yaml = request.form.get("runtime_input_yaml", DEFAULT_RUNTIME_INPUT_YAML)
 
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
 
            if not execution_id:

                raise ValueError("Execution ID not found in response.")
 
        except Exception as e:

            return render_template("pipeline_run.html",

                                   project_id=project_id,

                                   pipeline_id=pipeline_id,

                                   runtime_input_yaml=runtime_input_yaml,

                                   error=f"Failed to trigger pipeline: {str(e)}",

                                   success=None)
 
        return redirect(url_for("pipeline_run", project_id=project_id, pipeline_id=pipeline_id, execution_id=execution_id))
 
    else:

        # GET method: view execution details

        execution_id = request.args.get("execution_id")

        page = int(request.args.get("page", 0))

        size = int(request.args.get("size", 10))

        search_term = request.args.get("search_term", "")
 
        if not execution_id:

            return render_template("pipeline_run.html",

                                   project_id=project_id,

                                   pipeline_id=pipeline_id,

                                   execution_id=None,

                                   error="Execution ID missing",

                                   detailed_execution=None,

                                   execution_status=None,

                                   execution_name=None,

                                   plan_execution_id=None,

                                   triggered_by=None,

                                   failure_message=None,

                                   failed_nodes=[],

                                   pipeline_yaml=None,

                                   pipeline_steps=[],

                                   stages=[],

                                   failed_stages=[],

                                   successful_stages=[],

                                   running_stages=[],

                                   total_stages=0,

                                   page=page,

                                   size=size,

                                   search_term=search_term)
 
        headers = {

            "x-api-key": HARNESS_API_KEY,

            "Content-Type": "application/json"

        }
 
        try:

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
 
            yaml_url = (

                f"https://app.harness.io/pipeline/api/pipelines/{pipeline_id}"

                f"?accountIdentifier={HARNESS_ACCOUNT_ID}&orgIdentifier={ORG_ID}&projectIdentifier={project_id}"

                f"&template_applied=false"

            )

            yaml_resp = requests.get(yaml_url, headers=headers)

            yaml_resp.raise_for_status()

            yaml_json = yaml_resp.json()
 
            pipeline_yaml = yaml_json.get("data", {}).get("yamlPipeline") or yaml_json.get("data", {}).get("yaml")
 
            pipeline_steps = []

            if pipeline_yaml:

                try:

                    parsed_yaml = yaml.safe_load(pipeline_yaml)

                    stages_list = parsed_yaml.get('pipeline', {}).get('stages', [])

                    for stage_entry in stages_list:

                        stage = stage_entry.get('stage', {})

                        steps = stage.get('spec', {}).get('execution', {}).get('steps', [])

                        for step_entry in steps:

                            step = step_entry.get('step', {})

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

            return render_template("pipeline_run.html",

                                   project_id=project_id,

                                   pipeline_id=pipeline_id,

                                   execution_id=execution_id,

                                   error=f"API request failed: {str(e)}",

                                   detailed_execution=None,

                                   execution_status=None,

                                   execution_name=None,

                                   plan_execution_id=None,

                                   triggered_by=None,

                                   failure_message=None,

                                   failed_nodes=[],

                                   pipeline_yaml=None,

                                   pipeline_steps=[],

                                   stages=[],

                                   failed_stages=[],

                                   successful_stages=[],

                                   running_stages=[],

                                   total_stages=0,

                                   page=page,

                                   size=size,

                                   search_term=search_term)
 
        return render_template("pipeline_run.html",

                               project_id=project_id,

                               pipeline_id=pipeline_id,

                               execution_id=execution_id,

                               detailed_execution=detailed_execution_info,

                               execution_status=execution_status,

                               execution_name=execution_name,

                               plan_execution_id=plan_execution_id,

                               triggered_by=triggered_by,

                               failure_message=failure_message,

                               failed_nodes=failed_nodes,

                               pipeline_yaml=pipeline_yaml,

                               pipeline_steps=pipeline_steps,

                               stages=stages,

                               failed_stages=failed_stages,

                               successful_stages=successful_stages,

                               running_stages=running_stages,

                               total_stages=total_stages,

                               error=None,

                               page=page,

                               size=size,

                               search_term=search_term)
 

if __name__ == "__main__":
    app.run(debug=True)