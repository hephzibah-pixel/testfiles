# Echo Automation API - Usage Examples

> **Note:** Practice details are now provided via the API payload. The `echo_id.json` file is no longer used.

## Start Automation Endpoint

### Endpoint
`POST /start`

### Request Payload Structure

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
    ]
}
```

### Field Descriptions

- **practice_list** (required, array): List of practices to process
  - **practice_name** (required, string): Name of the practice
  - **echo_id** (required, string): Echo application ID
  - **billing_id** (optional, string): Billing application ID (can be null)

### Example Requests

#### Using cURL

```bash
curl -X POST "http://localhost:8000/start" \
  -H "Content-Type: application/json" \
  -d '{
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
    ]
  }'
```

#### Using Python requests

```python
import requests

url = "http://localhost:8000/start"
payload = {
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
    ]
}

response = requests.post(url, json=payload)
print(response.json())
```

#### Using JavaScript/Node.js (fetch)

```javascript
fetch('http://localhost:8000/start', {
  method: 'POST',
  headers: {
    'Content-Type': 'application/json',
  },
  body: JSON.stringify({
    practice_list: [
      {
        practice_name: "Echo - ASSC",
        echo_id: "2531026",
        billing_id: "3740226"
      },
      {
        practice_name: "Echo - Divani Derm",
        echo_id: "2542334",
        billing_id: "3740255"
      }
    ]
  })
})
.then(response => response.json())
.then(data => console.log(data));
```

#### Single Practice Example

```json
{
    "practice_list": [
        {
            "practice_name": "Echo - ASSC",
            "echo_id": "2531026",
            "billing_id": "3740226"
        }
    ]
}
```

#### Practice without Billing ID

```json
{
    "practice_list": [
        {
            "practice_name": "Echo - Test Practice",
            "echo_id": "1234567",
            "billing_id": null
        }
    ]
}
```

### Response Examples

#### Success Response

```json
{
    "status": "started",
    "message": "Automation started for 2 practice(s)",
    "practices": [
        "Echo - ASSC",
        "Echo - Divani Derm"
    ]
}
```

#### Error Response (Already Running)

```json
{
    "detail": "Automation is already running"
}
```

### Stop Automation Endpoint

#### Endpoint
`POST /stop`

#### Example Request

```bash
curl -X POST "http://localhost:8000/stop"
```

#### Response

```json
{
    "status": "stopping"
}
```

## Interactive API Documentation

Once the server is running, you can access:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

These provide interactive documentation where you can test the API directly from your browser.

