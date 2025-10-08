from fastapi import APIRouter, UploadFile, File, Depends
from sqlalchemy.orm import Session
from typing import List
import os, shutil
from .. import models, database

router = APIRouter(prefix="/attachments", tags=["attachments"])

UPLOAD_DIR = "attached_assets/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@router.post("/upload/{message_id}")
async def upload_files(
    message_id: int,
    files: List[UploadFile] = File(...),
    db: Session = Depends(database.get_db)
):
    saved_files = []
    for file in files:
        file_path = os.path.join(UPLOAD_DIR, file.filename)
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        attachment = models.attachment.Attachment(
            filename=file.filename,
            filepath=file_path,
            content_type=file.content_type,
            message_id=message_id
        )
        db.add(attachment)
        saved_files.append(file.filename)

    db.commit()
    return {"uploaded_files": saved_files}

#dd