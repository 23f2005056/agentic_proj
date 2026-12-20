\# THE TRIBUNAL — TECHNICAL ARCHITECTURE



\*\*Project ID:\*\* TRB-JS-001  

\*\*Document:\*\* Technical Architecture  

\*\*Version:\*\* 1.0  

\*\*Status:\*\* Proposed architecture



\## 1. Architectural Objective



Build a web application that accepts the agreed Tribunal case, executes four advocate agents and three independent judge agents, validates their outputs, and presents their results with a complete execution history.



The architecture must prioritize:



\- Correctness of agent execution.

\- Independence of judicial reasoning.

\- Reliable error handling.

\- Traceable execution records.

\- Clear separation between frontend and backend.

\- Practical deployment within the project deadline.



\## 2. High-Level Architecture



The application consists of four main layers:



1\. React frontend.

2\. FastAPI backend.

3\. Agent orchestration and validation layer.

4\. LLM provider and persistence layer.



\### Data flow



User → React frontend → FastAPI backend → Agent orchestration → LLM provider



Agent outputs → Output validation → Persistence → FastAPI response → React frontend



The frontend must not independently generate, modify or fabricate agent arguments or judicial verdicts.



\## 3. Frontend



\*\*Proposed technology:\*\* React with Vite.



Responsibilities:



\- Display the case and agreed charge sheet.

\- Allow the user to initiate proceedings.

\- Display advocate execution status and arguments.

\- Display judge execution status and verdicts.

\- Show errors and retry options.

\- Display audit records.

\- Communicate with the backend through documented API endpoints.



The frontend must not contain API keys, provider credentials, agent prompts that are intended to remain server-side, or hardcoded demonstration verdicts presented as actual results.



\## 4. Backend



\*\*Proposed technology:\*\* Python with FastAPI.



Responsibilities:



\- Receive and validate frontend requests.

\- Load the agreed case specification.

\- Coordinate advocate executions.

\- Validate advocate outputs.

\- Prepare judge-specific inputs.

\- Execute the three judges independently.

\- Validate judicial outputs.

\- Persist execution records.

\- Return actual results and statuses to the frontend.



The backend is the authoritative source of execution status and agent results.



\## 5. Agent Orchestration



The orchestration layer should contain separate modules for:



\- Advocate agents.

\- Judge agents.

\- Execution coordination.

\- Output validation.

\- Provider communication.



Each agent must have a distinct identity, role instructions and output requirements.



\### Advocate execution



Execute the four advocates as separate agent calls.



Each advocate receives the agreed charge sheet and its own role instructions.



The orchestration layer collects the four outputs and validates their required structure.



\### Judge execution



After advocate validation, execute the three judges as separate agent calls.



Each judge receives:



\- The agreed charge sheet.

\- The four validated advocate arguments.

\- Its own judicial instructions.



Each judge must receive no information about the other judges' execution or verdict.



The application must not use a shared conversation history between judges.



Parallel execution may be used if it preserves these isolation requirements.



\### Output validation



Validate the required fields and permitted verdict labels.



An invalid response must be recorded as INVALID\_OUTPUT, not silently converted into a valid verdict.



\## 6. LLM Provider Integration



Use a backend-only provider integration.



The provider should be accessed through a small adapter interface so that the application is not tightly coupled to one provider.



Provider configuration should be read from environment variables.



Required considerations:



\- API key must remain server-side.

\- Model and provider should be configurable.

\- Provider errors must be handled.

\- Timeouts must be handled.

\- Actual model/provider information should be recorded where available.

\- Failed calls must not be presented as successful agent outputs.



\*\*Decision pending:\*\* Final LLM provider and model selection must be verified against availability, cost, rate limits and deployment compatibility before implementation.



\## 7. Persistence and Audit Records



The application must preserve enough information to reconstruct and inspect the proceedings.



At minimum, persist:



\- Case identifier.

\- Execution identifier.

\- Agent identifier and role.

\- Execution stage.

\- Input or input reference.

\- Output or output reference.

\- Execution status.

\- Start and completion timestamps.

\- Provider/model information where available.

\- Validation result.

\- Error information where applicable.



The persistence technology must support reliable deployment and must not lose audit records when the application restarts.



\*\*Decision pending:\*\* Final database selection must be made after checking deployment support and available hosting limits.



\## 8. API Design



The backend should expose clearly separated endpoints.



Proposed endpoints:



| Method | Endpoint | Purpose |

|---|---|---|

| GET | `/api/health` | Backend health check |

| GET | `/api/cases/TRB-JS-001` | Retrieve case details |

| POST | `/api/cases/TRB-JS-001/run` | Start Tribunal proceedings |

| GET | `/api/runs/{run\_id}` | Retrieve execution status and results |

| GET | `/api/runs/{run\_id}/audit` | Retrieve audit records |

| POST | `/api/runs/{run\_id}/retry/{agent\_id}` | Retry an eligible failed execution |



The final API contract must define request and response schemas, validation errors and status codes before frontend integration.



Long-running executions should not depend on a single short-lived HTTP request. The backend should return a run identifier and provide a way to retrieve progress and results.



\## 9. Execution State Management



Each agent execution should maintain one of these states:



\- PENDING

\- RUNNING

\- COMPLETED

\- FAILED

\- TIMED\_OUT

\- INVALID\_OUTPUT



A run must not be marked complete until all required stages have either completed or been explicitly recorded as failed.



The application must distinguish between:



\- A successful agent execution.

\- A successful output validation.

\- A failed or incomplete execution.



A retry must create a new execution record and preserve the original record.



\## 10. Security



\- Store provider API keys in environment variables.

\- Never commit `.env` files or credentials.

\- Never expose provider keys to the browser.

\- Validate incoming requests.

\- Restrict CORS to the deployed frontend origin in production.

\- Avoid exposing sensitive internal errors to users.

\- Keep execution records free of credentials.

\- Do not trust model-generated content as system instructions.



\## 11. Testing Strategy



\### Unit tests



Test:



\- Advocate output validation.

\- Judge output validation.

\- Verdict label restrictions.

\- Execution state transitions.

\- Input preparation.

\- Judge isolation.



\### Integration tests



Test:



\- Frontend-to-backend communication.

\- Backend-to-provider communication.

\- Complete advocate workflow.

\- Judge workflow using validated advocate outputs.

\- Persistence of execution records.

\- Retry behaviour.



\### Critical isolation tests



Verify that:



1\. All judges receive the same charge sheet.

2\. All judges receive the same four validated advocate arguments.

3\. Each judge receives only its own judicial profile.

4\. No judge receives another judge's output.

5\. One judge's failure does not overwrite another judge's result.

6\. No aggregate verdict is generated.



\### Failure tests



Test provider errors, timeouts, invalid responses and incomplete executions.



\## 12. Deployment Architecture



The deployed application must provide a publicly accessible frontend URL and a functioning backend.



The deployment arrangement must support:



\- Frontend access over HTTPS.

\- Backend API access over HTTPS.

\- Correct CORS configuration.

\- Server-side provider credentials.

\- Persistent audit records.

\- Environment-based configuration.



\*\*Deployment options to evaluate:\*\*



\- Frontend: Vercel or an equivalent static hosting service.

\- Backend: Render or an equivalent Python hosting service.

\- Database: A managed persistent database compatible with the selected hosting arrangement.



The final hosting and database combination must be tested before the deployment is considered complete.



\## 13. Implementation Order



Implementation should follow this order:



1\. Establish backend project structure and configuration.

2\. Implement provider adapter.

3\. Implement advocate agent interfaces.

4\. Implement judge agent interfaces.

5\. Implement output validation.

6\. Implement independent execution orchestration.

7\. Implement persistence and audit records.

8\. Implement API endpoints.

9\. Implement React frontend.

10\. Integrate frontend with actual backend endpoints.

11\. Run unit and integration tests.

12\. Deploy and verify the public application.



Do not introduce unrelated features before the required workflow is working.



\## 14. Architecture Acceptance Criteria



The architecture is accepted when:



\- The frontend communicates with the actual backend.

\- All seven agents execute through the backend.

\- The backend obtains actual model-generated outputs.

\- Advocate and judge outputs are validated.

\- Judicial executions are independent.

\- Execution failures are preserved and visible.

\- Audit records are persisted.

\- No verdict is fabricated or automatically aggregated.

\- The deployed application works through its public URL.



\---



\*\*End of Technical Architecture\*\*

