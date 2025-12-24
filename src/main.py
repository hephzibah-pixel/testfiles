import sys
import os
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel, Field

# Configure Prefect BEFORE any imports that might use it
os.environ["PREFECT_API_URL"] = os.getenv("PREFECT_API_URL", "http://localhost:4200/api")

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from playwright.async_api import async_playwright
from src.fixtures.automation import automation_app
from src.utils.logger import setup_logger
from src.utils.settings import USER_DATA_DIR
import asyncio
import shutil
import os
import psutil
import subprocess

logger = setup_logger("main_automation")

app = FastAPI(
    title="Echo Automation API",
    description="API for automating Echo and Billing portal operations",
    version="1.0.0"
)

# Pydantic Models for Request Payload
class Practice(BaseModel):
    """Practice information model"""
    practice_name: str = Field(..., description="Name of the practice", json_schema_extra={"example": "Echo - ASSC"})
    echo_id: str = Field(..., description="Echo application ID", json_schema_extra={"example": "2531026"})
    billing_id: Optional[str] = Field(None, description="Billing application ID", json_schema_extra={"example": "3740226"})

class StartAutomationRequest(BaseModel):
    """Request payload for starting automation"""
    practice_list: List[Practice] = Field(..., description="List of practices to process", min_length=1)
    startDate: str = Field(..., description="Start date for filtering data (MM-DD-YYYY format)", json_schema_extra={"example": "11-01-2025"})
    endDate: str = Field(..., description="End date for filtering data (MM-DD-YYYY format)", json_schema_extra={"example": "12-16-2025"})

automation_task: asyncio.Task | None = None

@app.get("/", response_class=HTMLResponse)
async def root():
    """Root endpoint - Web UI for automation"""
    logger.info("Root endpoint called - serving UI")
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Echo Automation API</title>
        <style>
            body { font-family: Arial, sans-serif; max-width: 1200px; margin: 50px auto; padding: 20px; background-color: #f5f5f5; }
            .container { background: white; padding: 30px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
            h1 { color: #333; border-bottom: 3px solid #4CAF50; padding-bottom: 10px; }
            .section { margin: 30px 0; }
            .practice-form { background: #f9f9f9; padding: 20px; border-radius: 5px; margin: 15px 0; border-left: 4px solid #4CAF50; }
            .form-group { margin: 15px 0; }
            label { display: block; margin-bottom: 5px; font-weight: bold; color: #555; }
            input[type="text"] { width: 100%; padding: 10px; border: 1px solid #ddd; border-radius: 4px; box-sizing: border-box; font-size: 14px; }
            button { background-color: #4CAF50; color: white; padding: 12px 24px; border: none; border-radius: 4px; cursor: pointer; font-size: 16px; margin: 5px; }
            button:hover { background-color: #45a049; }
            button.danger { background-color: #f44336; }
            button.danger:hover { background-color: #da190b; }
            .btn-add { background-color: #2196F3; }
            .btn-add:hover { background-color: #0b7dda; }
            .btn-remove { background-color: #ff9800; }
            .btn-remove:hover { background-color: #e68900; }
            #response { margin-top: 20px; padding: 15px; border-radius: 4px; display: none; }
            .success { background-color: #d4edda; border: 1px solid #c3e6cb; color: #155724; }
            .error { background-color: #f8d7da; border: 1px solid #f5c6cb; color: #721c24; }
            .info { background-color: #d1ecf1; border: 1px solid #bee5eb; color: #0c5460; }
            .links { margin-top: 30px; padding-top: 20px; border-top: 1px solid #ddd; }
            .links a { color: #4CAF50; text-decoration: none; margin-right: 20px; }
            .links a:hover { text-decoration: underline; }
            pre { background: #f4f4f4; padding: 10px; border-radius: 4px; overflow-x: auto; }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🚀 Echo Automation API</h1>
            <div class="section">
                <h2>Start Automation</h2>
                <p>Add practice details below and click "Start Automation" to begin processing.</p>
                <form id="automationForm">
                    <div id="practicesContainer">
                        <div class="practice-form" data-index="0">
                            <h3>Practice #1</h3>
                            <div class="form-group">
                                <label for="practice_name_0">Practice Name *</label>
                                <input type="text" id="practice_name_0" name="practice_name" placeholder="Echo - ASSC" required>
                            </div>
                            <div class="form-group">
                                <label for="echo_id_0">Echo ID *</label>
                                <input type="text" id="echo_id_0" name="echo_id" placeholder="2531026" required>
                            </div>
                            <div class="form-group">
                                <label for="billing_id_0">Billing ID (Optional)</label>
                                <input type="text" id="billing_id_0" name="billing_id" placeholder="3740226">
                            </div>
                            <button type="button" class="btn-remove" onclick="removePractice(0)" style="display:none;">Remove Practice</button>
                        </div>
                    </div>
                    <button type="button" class="btn-add" onclick="addPractice()">+ Add Another Practice</button>
                    <br><br>
                    <div class="practice-form" style="border-left-color: #2196F3;">
                        <h3>Date Range</h3>
                        <div class="form-group">
                            <label for="startDate">Start Date * (MM-DD-YYYY)</label>
                            <input type="text" id="startDate" name="startDate" placeholder="11-01-2025" required pattern="\\d{2}-\\d{2}-\\d{4}">
                        </div>
                        <div class="form-group">
                            <label for="endDate">End Date * (MM-DD-YYYY)</label>
                            <input type="text" id="endDate" name="endDate" placeholder="12-16-2025" required pattern="\\d{2}-\\d{2}-\\d{4}">
                        </div>
                    </div>
                    <br>
                    <button type="submit">Start Automation</button>
                    <button type="button" class="danger" onclick="stopAutomation()">Stop Automation</button>
                </form>
                <div id="response"></div>
            </div>
            <div class="links">
                <h3>API Documentation</h3>
                <a href="/docs" target="_blank">📚 Swagger UI (Interactive API Docs)</a>
                <a href="/redoc" target="_blank">📖 ReDoc (Alternative Docs)</a>
            </div>
        </div>
        <script>
            let practiceCount = 1;
            function addPractice() {
                const container = document.getElementById('practicesContainer');
                const newPractice = document.createElement('div');
                newPractice.className = 'practice-form';
                newPractice.setAttribute('data-index', practiceCount);
                newPractice.innerHTML = `<h3>Practice #${practiceCount + 1}</h3>
                    <div class="form-group"><label for="practice_name_${practiceCount}">Practice Name *</label>
                    <input type="text" id="practice_name_${practiceCount}" name="practice_name" placeholder="Echo - Divani Derm" required></div>
                    <div class="form-group"><label for="echo_id_${practiceCount}">Echo ID *</label>
                    <input type="text" id="echo_id_${practiceCount}" name="echo_id" placeholder="2542334" required></div>
                    <div class="form-group"><label for="billing_id_${practiceCount}">Billing ID (Optional)</label>
                    <input type="text" id="billing_id_${practiceCount}" name="billing_id" placeholder="3740255"></div>
                    <button type="button" class="btn-remove" onclick="removePractice(${practiceCount})">Remove Practice</button>`;
                container.appendChild(newPractice);
                practiceCount++;
                updateRemoveButtons();
            }
            function removePractice(index) {
                const practice = document.querySelector(`[data-index="${index}"]`);
                if (practice) { practice.remove(); updateRemoveButtons(); }
            }
            function updateRemoveButtons() {
                const practices = document.querySelectorAll('.practice-form');
                practices.forEach((practice, idx) => {
                    const removeBtn = practice.querySelector('.btn-remove');
                    if (removeBtn) removeBtn.style.display = practices.length > 1 ? 'inline-block' : 'none';
                });
            }
            function showResponse(message, type) {
                const responseDiv = document.getElementById('response');
                responseDiv.className = type;
                responseDiv.style.display = 'block';
                responseDiv.innerHTML = `<pre>${JSON.stringify(message, null, 2)}</pre>`;
                responseDiv.scrollIntoView({ behavior: 'smooth' });
            }
            document.getElementById('automationForm').addEventListener('submit', async (e) => {
                e.preventDefault();
                const practices = [];
                const practiceForms = document.querySelectorAll('.practice-form');
                practiceForms.forEach((form, index) => {
                    const practiceName = form.querySelector('[name="practice_name"]').value.trim();
                    const echoId = form.querySelector('[name="echo_id"]').value.trim();
                    const billingId = form.querySelector('[name="billing_id"]').value.trim();
                    if (practiceName && echoId) {
                        practices.push({ practice_name: practiceName, echo_id: echoId, billing_id: billingId || null });
                    }
                });
                if (practices.length === 0) {
                    showResponse({ error: 'Please add at least one practice' }, 'error');
                    return;
                }
                const startDate = document.getElementById('startDate').value.trim();
                const endDate = document.getElementById('endDate').value.trim();
                if (!startDate || !endDate) {
                    showResponse({ error: 'Please provide both start date and end date' }, 'error');
                    return;
                }
                const payload = { practice_list: practices, startDate: startDate, endDate: endDate };
                try {
                    showResponse({ status: 'Sending request...', payload }, 'info');
                    const response = await fetch('/start', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify(payload)
                    });
                    const data = await response.json();
                    showResponse(data, response.ok ? 'success' : 'error');
                } catch (error) {
                    showResponse({ error: error.message }, 'error');
                }
            });
            async function stopAutomation() {
                try {
                    const response = await fetch('/stop', { method: 'POST' });
                    const data = await response.json();
                    showResponse(data, response.ok ? 'success' : 'info');
                } catch (error) {
                    showResponse({ error: error.message }, 'error');
                }
            }
            updateRemoveButtons();
        </script>
    </body>
    </html>
    """
    return html_content

@app.post("/start")
async def start_automation(request: StartAutomationRequest):
    """
    Start automation for the provided practice list
    
    **Example Payload:**
    ```json
    {
        "practice_list": [
            {
                "practice_name": "Echo - ASSC",
                "echo_id": "2531026",
                "billing_id": "3740226"
            },
            {
                "practice_name": "Echo - Divani Derm",
                "echo_id": "2542334",
                "billing_id": "3740255"
            }
        ],
        "startDate": "11-01-2025",
        "endDate": "12-16-2025"
    }
    ```
    """
    global automation_task

    if automation_task and not automation_task.done():
        logger.info("Automation already running")
        raise HTTPException(status_code=409, detail="Automation is already running")

    # Convert Pydantic models to dict format expected by automation_app
    # Format: {"practice_name": {"echo_id": "...", "billing_id": "..."}}
    practice_data = {}
    for practice in request.practice_list:
        practice_data[practice.practice_name] = {
            "echo_id": practice.echo_id,
            "billing_id": practice.billing_id if practice.billing_id else None
        }

    async def runner():
        try:
            logger.info(f"Automation started for {len(request.practice_list)} practice(s)")
            logger.info(f"Date range: {request.startDate} to {request.endDate}")
            async with async_playwright() as playwright:
                await automation_app(playwright, logger, practice_data, request.startDate, request.endDate)
            logger.info("Automation finished successfully")
        except asyncio.CancelledError:
            logger.warning("Automation cancelled")
        except Exception as e:
            logger.error(f"Automation failed: {e}", exc_info=True)
            raise

    automation_task = asyncio.create_task(runner())
    return {
        "status": "started",
        "message": f"Automation started for {len(request.practice_list)} practice(s)",
        "practices": [p.practice_name for p in request.practice_list]
    }

@app.post("/stop")
async def stop_automation():
    """
    Stop the running automation, close all Chromium browsers, and clean up user data folder.
    """
    global automation_task

    if not automation_task or automation_task.done():
        logger.info("No automation running")
        return {"status": "not running"}

    # Cancel the automation task
    automation_task.cancel()
    logger.info("Stop requested - cancelling automation task")
    
    # Wait a moment for graceful cancellation
    try:
        await asyncio.wait_for(automation_task, timeout=5.0)
    except (asyncio.CancelledError, asyncio.TimeoutError):
        pass
    
    # Kill all Chromium processes launched by this application
    try:
        killed_count = 0
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                # Check if it's a chromium/chrome process with our user data dir
                if proc.info['name'] and 'chrome' in proc.info['name'].lower():
                    cmdline = proc.info.get('cmdline', [])
                    if cmdline and any('playwright user data' in str(arg) for arg in cmdline):
                        logger.info(f"Killing Chromium process: PID {proc.info['pid']}")
                        proc.kill()
                        killed_count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
        
        if killed_count > 0:
            logger.info(f"Killed {killed_count} Chromium browser process(es)")
            # Wait for processes to terminate
            await asyncio.sleep(2)
    except Exception as e:
        logger.error(f"Error killing browser processes: {e}")
    
    # Clean up playwright user data folder
    try:
        user_data_path = os.path.abspath(USER_DATA_DIR)
        if os.path.exists(user_data_path):
            logger.info(f"Cleaning up user data directory: {user_data_path}")
            shutil.rmtree(user_data_path)
            logger.info("Successfully cleaned up playwright user data folder")
            cleanup_status = "cleaned"
        else:
            logger.info("User data directory does not exist, nothing to clean")
            cleanup_status = "not_found"
    except Exception as e:
        logger.error(f"Error cleaning up user data folder: {e}")
        cleanup_status = f"error: {str(e)}"
    
    return {
        "status": "stopped",
        "message": "Automation stopped, browsers closed, and user data cleaned",
        "cleanup": cleanup_status
    }

if __name__ == "__main__":
    import uvicorn
    logger.info("Starting FastAPI server")
    uvicorn.run(app, host="localhost", port=8000)





































































# from fastapi import FastAPI
# from playwright.async_api import async_playwright
# from src.automation.app import automation_app
# import asyncio 
# from src.utils.logger import setup_logger

# logger = setup_logger("main_automation")

# app = FastAPI() 
# automation_task = None

# @app.get("/")
# async def root(): 
#     logger.info("Root endpoint called")
#     return {"message": "Server is running"}

# # @app.post("/start")
# # async def run_automation(): 
# #     global automation_task

# #     if automation_task and not automation_task.done():
# #         logger.info("Attempted to start automation, but it's already running")
# #         return {"status": "already running"}

# #     async with async_playwright() as playwright:
# #         await automation_app(playwright) 

# #     automation_task = asyncio.create_task(run())
# #     return {"status": "started"}  

# @app.post("/start")
# async def run_automation(): 
#     global automation_task

#     if automation_task and not automation_task.done():
#         logger.info("Attempted to start automation, but it's already running")
#         return {"status": "already running"}

#     async def run():
#         try:
#             logger.info("Starting automation...")
#             async with async_playwright() as playwright:
#                 await automation_app(playwright) 
#             logger.info("Automation finished successfully")
#         except asyncio.CancelledError:
#             logger.warning("Automation cancelled")
#         except Exception as e:
#             logger.error(f"Automation failed: {e}")

#     automation_task = asyncio.create_task(run())
#     return {"status": "started"}

# @app.post("/stop")
# async def stop_automation():
#     global automation_task

#     if not automation_task:
#         logger.info("Attempted to stop automation, but it is not running")
#         return {"status": "not running"}

#     automation_task.cancel()
#     logger.info("Automation stop requested")
#     return {"status": "stopped"}


# if __name__ == "__main__":
#     import uvicorn 
#     logger.info("Starting FastAPI server...")
#     uvicorn.run("main:app", host="localhost", port=8000, reload=True)



