"""
Attachment Service for CRM Communication Module
Handles file uploads, storage, validation, and retrieval
"""

import os
import uuid
import aiofiles
from pathlib import Path
from typing import List, Dict, Any, Optional
from fastapi import UploadFile, HTTPException
from fastapi.responses import FileResponse
import mimetypes
import hashlib

# Configuration
ATTACHMENTS_DIR = Path("app/attachments")
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB limit
ALLOWED_EXTENSIONS = {
    '.pdf', '.doc', '.docx', '.txt', '.rtf',  # Documents
    '.jpg', '.jpeg', '.png', '.gif', '.bmp',  # Images
    '.zip', '.rar', '.7z',  # Archives
    '.xls', '.xlsx', '.csv',  # Spreadsheets
    '.ppt', '.pptx',  # Presentations
    '.mp4', '.avi', '.mov', '.wmv',  # Videos (small)
    '.mp3', '.wav', '.ogg',  # Audio
}

class AttachmentService:
    
    @staticmethod
    def ensure_attachments_dir():
        """Ensure attachments directory exists"""
        ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
    
    @staticmethod
    def sanitize_filename(filename: str) -> str:
        """Sanitize filename to prevent path traversal and other security issues"""
        # Remove directory separators and other dangerous characters
        safe_chars = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_"
        sanitized = "".join(c for c in filename if c in safe_chars)
        
        # Ensure we don't have an empty filename
        if not sanitized:
            sanitized = "attachment"
        
        # Limit length
        if len(sanitized) > 100:
            name, ext = os.path.splitext(sanitized)
            sanitized = name[:95] + ext
            
        return sanitized
    
    @staticmethod
    def validate_file(file: UploadFile) -> bool:
        """Validate file size and extension"""
        if not file.filename:
            return False
            
        # Check file extension
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in ALLOWED_EXTENSIONS:
            return False
            
        # File size is checked in the upload process
        return True
    
    @staticmethod
    async def save_attachment(file: UploadFile, message_id: int) -> Dict[str, Any]:
        """
        Save uploaded file and return attachment metadata
        Returns: {
            "id": "<uuid>",
            "name": "<original_filename>", 
            "content_type": "mime/type",
            "size": <bytes>,
            "path": "<relative_path>"
        }
        """
        AttachmentService.ensure_attachments_dir()
        
        # Validate file
        if not AttachmentService.validate_file(file):
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid file type or name. Allowed extensions: {', '.join(ALLOWED_EXTENSIONS)}"
            )
        
        # Generate unique attachment ID
        attachment_id = str(uuid.uuid4())
        
        # Sanitize filename
        safe_filename = AttachmentService.sanitize_filename(file.filename)
        
        # Create message-specific directory
        message_dir = ATTACHMENTS_DIR / str(message_id)
        message_dir.mkdir(exist_ok=True)
        
        # Create file path with unique ID + original extension
        file_ext = Path(safe_filename).suffix
        storage_filename = f"{attachment_id}{file_ext}"
        file_path = message_dir / storage_filename
        
        # Read and validate file size
        content = await file.read()
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413, 
                detail=f"File too large. Maximum size: {MAX_FILE_SIZE // 1024 // 1024}MB"
            )
        
        # Save file
        async with aiofiles.open(file_path, 'wb') as f:
            await f.write(content)
        
        # Determine content type
        content_type = file.content_type or mimetypes.guess_type(safe_filename)[0] or 'application/octet-stream'
        
        # Create attachment metadata
        attachment_meta = {
            "id": attachment_id,
            "name": safe_filename,
            "content_type": content_type,
            "size": len(content),
            "path": str(file_path.relative_to(Path("app")))
        }
        
        return attachment_meta
    
    @staticmethod
    async def save_multiple_attachments(files: List[UploadFile], message_id: int) -> List[Dict[str, Any]]:
        """Save multiple files and return list of attachment metadata"""
        attachments = []
        
        for file in files:
            if file.filename:  # Skip empty file slots
                attachment_meta = await AttachmentService.save_attachment(file, message_id)
                attachments.append(attachment_meta)
        
        return attachments
    
    @staticmethod
    def get_attachment_path(message_id: int, attachment_id: str) -> Optional[Path]:
        """Get full path to attachment file"""
        message_dir = ATTACHMENTS_DIR / str(message_id)
        
        # Find file with matching attachment ID (any extension)
        if message_dir.exists():
            for file_path in message_dir.iterdir():
                if file_path.stem == attachment_id:
                    return file_path
        
        return None
    
    @staticmethod
    async def get_attachment_response(
        message_id: int, 
        attachment_id: str, 
        attachment_metadata: List[Dict[str, Any]]
    ) -> FileResponse:
        """Create FileResponse for attachment download"""
        
        # Find attachment metadata
        attachment_meta = None
        for meta in attachment_metadata:
            if meta["id"] == attachment_id:
                attachment_meta = meta
                break
        
        if not attachment_meta:
            raise HTTPException(status_code=404, detail="Attachment metadata not found")
        
        # Get file path
        file_path = AttachmentService.get_attachment_path(message_id, attachment_id)
        
        if not file_path or not file_path.exists():
            raise HTTPException(status_code=404, detail="Attachment file not found")
        
        # Return file response with proper headers
        return FileResponse(
            path=str(file_path),
            filename=attachment_meta["name"],
            media_type=attachment_meta["content_type"],
            headers={
                "Content-Disposition": f"attachment; filename=\"{attachment_meta['name']}\""
            }
        )
    
    @staticmethod
    def cleanup_message_attachments(message_id: int):
        """Remove all attachments for a message (when message is deleted)"""
        message_dir = ATTACHMENTS_DIR / str(message_id)
        
        if message_dir.exists():
            for file_path in message_dir.iterdir():
                try:
                    file_path.unlink()
                except OSError:
                    pass
            
            try:
                message_dir.rmdir()
            except OSError:
                pass
    
    @staticmethod
    def get_file_hash(file_path: Path) -> str:
        """Get SHA256 hash of file for integrity checking"""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(4096), b""):
                sha256_hash.update(chunk)
        return sha256_hash.hexdigest()