import base64
from typing import List, Dict, Any, Optional
from app.config import GRAPH_API
import requests
import logging
from datetime import datetime
GRAPH_API_URL = "https://graph.microsoft.com/v1.0"

def send_email(access_token: str, recipient: str, subject: str, body: str):
    """Legacy function for backward compatibility"""
    return send_email_via_graph(access_token, recipient, subject, body)

def fetch_emails_from_graph(access_token: str, limit: int = 50):
    """
    Fetch recent emails from Microsoft Graph API safely.
    Handles missing fields, empty recipients, and parsing issues.
    """
    try:
        url = f"{GRAPH_API_URL}/me/messages?$top={limit}&$orderby=receivedDateTime desc"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }

        response = requests.get(url, headers=headers)
        response.raise_for_status()
        data = response.json()

        if "value" not in data:
            logging.error(f"Unexpected Graph API response: {data}")
            return {"success": False, "error": f"Unexpected response: {data}"}

        emails = []
        for item in data.get("value", []):
            try:
                # Parse receivedDateTime
                raw_received = item.get("receivedDateTime")
                received_at = None
                if raw_received:
                    try:
                        received_at = datetime.fromisoformat(raw_received.replace("Z", "+00:00"))
                    except Exception:
                        logging.warning(f"Failed to parse datetime: {raw_received}")
                        received_at = None

                # Sender
                sender = (
                    item.get("from", {})
                    .get("emailAddress", {})
                    .get("address", "")
                )

                # Receiver (handle missing/empty recipients safely)
                receiver = ""
                recipients = item.get("toRecipients", [])
                if recipients and isinstance(recipients, list):
                    receiver = (
                        recipients[0]
                        .get("emailAddress", {})
                        .get("address", "")
                    )

                # Body
                body = ""
                try:
                    body = (item.get("body", {}) or {}).get("content", "") or ""
                except Exception:
                    logging.warning("Failed to parse email body")
                    body = ""

                # Attachments metadata
                attachments = []
                if item.get("hasAttachments"):
                    try:
                        attachments = item.get("attachments", [])  # Sometimes empty if not expanded
                    except Exception:
                        attachments = []

                emails.append({
                    "graph_id": item.get("id"),
                    "subject": item.get("subject", ""),
                    "body": body.strip(),
                    "sender": sender,
                    "receiver": receiver,
                    "attachments": attachments,
                    "received_at": received_at
                })

            except Exception as e:
                logging.error(f"Error parsing Graph message: {e}")
                continue

        return {"success": True, "emails": emails}

    except Exception as e:
        logging.error(f"Graph API fetch failed: {e}")
        return {"success": False, "error": str(e)}

def mark_email_as_read(access_token: str, message_id: str) -> Dict[str, Any]:
    """
    Mark an email as read in Microsoft Graph API
    
    Args:
        access_token: Bearer token for Graph API
        message_id: Graph message ID to mark as read
        
    Returns:
        Dict containing success status or error details
    """
    try:
        url = f"{GRAPH_API}/me/messages/{message_id}"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
        payload = {"isRead": True}
        
        response = requests.patch(url, headers=headers, json=payload, timeout=30)
        
        if response.status_code in [200, 204]:  # Success
            return {
                "success": True,
                "message": "Email marked as read successfully"
            }
        else:
            error_data = response.json() if response.content else {}
            return {
                "success": False,
                "error": error_data.get("error", {}).get("message", f"HTTP {response.status_code}"),
                "status_code": response.status_code
            }
            
    except Exception as e:
        return {
            "success": False,
            "error": f"Failed to mark email as read: {str(e)}"
        }

def send_email_via_graph(access_token: str, candidate_email: str, subject: str, body: str, attachments: List[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Send email via Microsoft Graph API with attachment support
    
    Args:
        access_token: Bearer token for Graph API
        candidate_email: Recipient email address
        subject: Email subject
        body: Email body (HTML)
        attachments: List of attachment dicts with 'name', 'content' (base64), 'contentType'
        
    Returns:
        Dict containing status, message_id if successful, or error details
    """
    if attachments is None:
        attachments = []
    
    url = f"{GRAPH_API}/me/sendMail"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }
    
    # Prepare attachments in Graph API format
    graph_attachments = []
    for attachment in attachments:
        graph_attachments.append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": attachment.get("name", "attachment"),
            "contentType": attachment.get("contentType", "application/octet-stream"),
            "contentBytes": attachment.get("content", "")  # Should be base64 encoded
        })
    
    email_payload = {
        "message": {
            "subject": subject,
            "body": {
                "contentType": "HTML", 
                "content": body
            },
            "toRecipients": [
                {
                    "emailAddress": {
                        "address": candidate_email
                    }
                }
            ],
            "attachments": graph_attachments
        }
    }
    
    try:
        response = requests.post(url, headers=headers, json=email_payload, timeout=30)
        
        if response.status_code == 202:  # Graph API returns 202 for successful email send
            return {
                "success": True,
                "status": "sent",
                "message": "Email sent successfully via Graph API",
                "status_code": response.status_code
            }
        else:
            error_data = response.json() if response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": error_data.get("error", {}).get("message", f"HTTP {response.status_code}"),
                "status_code": response.status_code,
                "details": error_data
            }
            
    except requests.exceptions.Timeout:
        return {
            "success": False,
            "status": "failed", 
            "error": "Request timeout - Graph API took too long to respond"
        }
    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "status": "failed",
            "error": f"Network error: {str(e)}"
        }
    except Exception as e:
        return {
            "success": False,
            "status": "failed",
            "error": f"Unexpected error: {str(e)}"
        }

def list_emails(access_token: str, top: int = 10):
    url = f"{GRAPH_API}/me/messages?$top={top}&$orderby=receivedDateTime desc"
    headers = {"Authorization": f"Bearer {access_token}"}
    response = requests.get(url, headers=headers)
    return response.json()
def get_message(access_token: str, message_id: str):
    url = f"{GRAPH_API}/me/messages/{message_id}"
    headers = {"Authorization": f"Bearer {access_token}"}
    response = requests.get(url, headers=headers)
    return response.json()
import base64

def send_email_with_attachment(access_token: str, recipient: str, subject: str, body: str, filename: str, file_bytes: bytes, content_type: str):
    url = f"{GRAPH_API}/me/sendMail"
    headers = {"Authorization": f"Bearer {access_token}",
               "Content-Type": "application/json"}

    attachment = {
        "@odata.type": "#microsoft.graph.fileAttachment",
        "name": filename,
        "contentType": content_type,
        "contentBytes": base64.b64encode(file_bytes).decode("utf-8")
    }

    email_msg = {
        "message": {
            "subject": subject,
            "body": {"contentType": "HTML", "content": body},
            "toRecipients": [{"emailAddress": {"address": recipient}}],
            "attachments": [attachment]
        }
    }
    response = requests.post(url, headers=headers, json=email_msg)
    return response.json()
def list_attachments(access_token: str, message_id: str):
    url = f"{GRAPH_API}/me/messages/{message_id}/attachments"
    headers = {"Authorization": f"Bearer {access_token}"}
    response = requests.get(url, headers=headers)
    return response.json()

def reply_to_email_via_graph(access_token: str, message_id: str, body: str, attachments: List[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Reply to an email via Microsoft Graph API
    
    Args:
        access_token: Bearer token for Graph API
        message_id: Graph message ID to reply to
        body: Reply email body (HTML)
        attachments: List of attachment dicts with 'name', 'content' (base64), 'contentType'
        
    Returns:
        Dict containing status or error details
    """
    if attachments is None:
        attachments = []
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }
    
    try:
        # Always use createReply → PATCH → send workflow to preserve HTML formatting
        # Simple comment endpoint only supports plain text, but we need HTML support
        
        # Step 1: Create reply draft
        create_url = f"{GRAPH_API}/me/messages/{message_id}/createReply"
        create_response = requests.post(create_url, headers=headers, timeout=30)
        
        if create_response.status_code != 201:
            error_data = create_response.json() if create_response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": f"Failed to create reply draft: {error_data.get('error', {}).get('message', 'Unknown error')}",
                "status_code": create_response.status_code
            }
        
        draft_message = create_response.json()
        draft_id = draft_message.get("id")
        
        # Step 2: Update draft with body only (no attachments in PATCH)
        patch_url = f"{GRAPH_API}/me/messages/{draft_id}"
        patch_payload = {
            "body": {
                "contentType": "HTML",
                "content": body
            }
        }
        
        patch_response = requests.patch(patch_url, headers=headers, json=patch_payload, timeout=30)
        
        if patch_response.status_code not in [200, 204]:
            error_data = patch_response.json() if patch_response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": f"Failed to update reply draft body: {error_data.get('error', {}).get('message', 'Unknown error')}",
                "status_code": patch_response.status_code
            }
        
        # Step 3: Add each attachment individually
        for attachment in attachments:
            attachment_url = f"{GRAPH_API}/me/messages/{draft_id}/attachments"
            attachment_payload = {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": attachment.get("name", "attachment"),
                "contentType": attachment.get("contentType", "application/octet-stream"),
                "contentBytes": attachment.get("content", "")  # Base64 content mapped to contentBytes
            }
            
            attach_response = requests.post(attachment_url, headers=headers, json=attachment_payload, timeout=30)
            
            if attach_response.status_code not in [200, 201]:
                error_data = attach_response.json() if attach_response.content else {}
                return {
                    "success": False,
                    "status": "failed",
                    "error": f"Failed to add attachment '{attachment.get('name', 'unknown')}': {error_data.get('error', {}).get('message', 'Unknown error')}",
                    "status_code": attach_response.status_code
                }
        
        # Step 4: Send the draft
        send_url = f"{GRAPH_API}/me/messages/{draft_id}/send"
        send_response = requests.post(send_url, headers=headers, timeout=30)
        
        if send_response.status_code == 202:
            return {
                "success": True,
                "status": "sent",
                "message": "Reply sent successfully via Graph API",
                "status_code": send_response.status_code
            }
        else:
            error_data = send_response.json() if send_response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": f"Failed to send reply: {error_data.get('error', {}).get('message', 'Unknown error')}",
                "status_code": send_response.status_code
            }
            
    except requests.exceptions.Timeout:
        return {
            "success": False,
            "status": "failed", 
            "error": "Request timeout - Graph API took too long to respond"
        }
    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "status": "failed",
            "error": f"Network error: {str(e)}"
        }
    except Exception as e:
        return {
            "success": False,
            "status": "failed",
            "error": f"Unexpected error: {str(e)}"
        }

def forward_email_via_graph(access_token: str, message_id: str, to_recipients: List[str], body: str = "", attachments: List[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Forward an email via Microsoft Graph API
    
    Args:
        access_token: Bearer token for Graph API
        message_id: Graph message ID to forward
        to_recipients: List of recipient email addresses
        body: Optional additional message body (HTML)
        attachments: List of attachment dicts with 'name', 'content' (base64), 'contentType'
        
    Returns:
        Dict containing status or error details
    """
    if attachments is None:
        attachments = []
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }
    
    # Prepare recipients
    graph_recipients = []
    for recipient in to_recipients:
        graph_recipients.append({
            "emailAddress": {
                "address": recipient.strip()
            }
        })
    
    try:
        # Always use createForward → PATCH → send workflow to preserve HTML formatting
        # Simple comment endpoint only supports plain text, but we need HTML support
        
        # Step 1: Create forward draft
        create_url = f"{GRAPH_API}/me/messages/{message_id}/createForward"
        create_response = requests.post(create_url, headers=headers, timeout=30)
        
        if create_response.status_code != 201:
            error_data = create_response.json() if create_response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": f"Failed to create forward draft: {error_data.get('error', {}).get('message', 'Unknown error')}",
                "status_code": create_response.status_code
            }
        
        draft_message = create_response.json()
        draft_id = draft_message.get("id")
        
        # Step 2: Update draft with body and recipients only (no attachments in PATCH)
        patch_url = f"{GRAPH_API}/me/messages/{draft_id}"
        patch_payload = {
            "body": {
                "contentType": "HTML",
                "content": body
            },
            "toRecipients": graph_recipients
        }
        
        patch_response = requests.patch(patch_url, headers=headers, json=patch_payload, timeout=30)
        
        if patch_response.status_code not in [200, 204]:
            error_data = patch_response.json() if patch_response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": f"Failed to update forward draft: {error_data.get('error', {}).get('message', 'Unknown error')}",
                "status_code": patch_response.status_code
            }
        
        # Step 3: Add each attachment individually
        for attachment in attachments:
            attachment_url = f"{GRAPH_API}/me/messages/{draft_id}/attachments"
            attachment_payload = {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": attachment.get("name", "attachment"),
                "contentType": attachment.get("contentType", "application/octet-stream"),
                "contentBytes": attachment.get("content", "")  # Base64 content mapped to contentBytes
            }
            
            attach_response = requests.post(attachment_url, headers=headers, json=attachment_payload, timeout=30)
            
            if attach_response.status_code not in [200, 201]:
                error_data = attach_response.json() if attach_response.content else {}
                return {
                    "success": False,
                    "status": "failed",
                    "error": f"Failed to add attachment '{attachment.get('name', 'unknown')}': {error_data.get('error', {}).get('message', 'Unknown error')}",
                    "status_code": attach_response.status_code
                }
        
        # Step 4: Send the draft
        send_url = f"{GRAPH_API}/me/messages/{draft_id}/send"
        send_response = requests.post(send_url, headers=headers, timeout=30)
        
        if send_response.status_code == 202:
            return {
                "success": True,
                "status": "sent",
                "message": "Forward sent successfully via Graph API",
                "status_code": send_response.status_code
            }
        else:
            error_data = send_response.json() if send_response.content else {}
            return {
                "success": False,
                "status": "failed",
                "error": f"Failed to send forward: {error_data.get('error', {}).get('message', 'Unknown error')}",
                "status_code": send_response.status_code
            }
            
    except requests.exceptions.Timeout:
        return {
            "success": False,
            "status": "failed", 
            "error": "Request timeout - Graph API took too long to respond"
        }
    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "status": "failed",
            "error": f"Network error: {str(e)}"
        }
    except Exception as e:
        return {
            "success": False,
            "status": "failed",
            "error": f"Unexpected error: {str(e)}"
        }
