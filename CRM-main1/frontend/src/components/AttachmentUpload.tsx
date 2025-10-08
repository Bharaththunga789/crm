// import React, { useState } from 'react';
// import { Upload, Button, message } from 'antd';
// import { UploadOutlined, PaperClipOutlined } from '@ant-design/icons';
// import type { UploadFile } from 'antd';
// import axios from 'axios';

// interface AttachmentUploadProps {
//   onUploadSuccess?: (files: string[]) => void;
// }

// const AttachmentUpload: React.FC<AttachmentUploadProps> = ({ onUploadSuccess }) => {
//   const [fileList, setFileList] = useState<UploadFile[]>([]);
//   const [uploading, setUploading] = useState(false);

//   const handleChange = ({ fileList }: { fileList: UploadFile[] }) => {
//     setFileList(fileList);
//   };

//   const handleUpload = async () => {
//     const formData = new FormData();
//     fileList.forEach(file => {
//       formData.append('files', file.originFileObj as Blob);
//     });

//     setUploading(true);
//     try {
//       const res = await axios.post(
//         '/api/upload',   // ✅ proxy handles forwarding to FastAPI
//         formData,
//         { headers: { 'Content-Type': 'multipart/form-data' } }
//       );
//       message.success('Files uploaded successfully');
//       setFileList([]);
//       onUploadSuccess?.(res.data.uploaded_files);
//     } catch (error) {
//       message.error('Upload failed');
//     } finally {
//       setUploading(false);
//     }
//   };

//   return (
//     <div>
//       <Upload
//         multiple
//         fileList={fileList}
//         onChange={handleChange}
//         beforeUpload={() => false} // prevent auto upload
//       >
//         <Button icon={<PaperClipOutlined />}>Attachments</Button>
//       </Upload>
//       <Button
//         type="primary"
//         onClick={handleUpload}
//         disabled={fileList.length === 0}
//         loading={uploading}
//         style={{ marginTop: 10 }}
//         icon={<UploadOutlined />}
//       >
//         Upload
//       </Button>
//     </div>
//   );
// };

// export default AttachmentUpload;
import React, { useState } from "react";
import { Upload, Button, message } from "antd";
import { PlusOutlined } from "@ant-design/icons";  // ✅ remove UploadOutlined
import type { UploadFile } from "antd/es/upload/interface";


interface AttachmentUploadProps {
  onUpload: (files: UploadFile[]) => void;
}

const AttachmentUpload: React.FC<AttachmentUploadProps> = ({ onUpload }) => {
  const [fileList, setFileList] = useState<UploadFile[]>([]);

  const props = {
    name: "file",
    multiple: true,
    action: "/api/upload", // backend upload API
    fileList,
    onChange(info: any) {
      let newFileList = [...info.fileList];
      setFileList(newFileList);

      if (info.file.status === "done") {
        message.success(`${info.file.name} uploaded successfully`);
        onUpload(newFileList);
      } else if (info.file.status === "error") {
        message.error(`${info.file.name} upload failed.`);
      }
    },
  };

  return (
    <Upload {...props} showUploadList={false}>
      <Button
        type="text"
        shape="circle"
        icon={<PlusOutlined />}
        title="Attach file"
      />
    </Upload>
  );
};

export default AttachmentUpload;
