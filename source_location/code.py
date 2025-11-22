import boto3
import json
import time
import os

s3 = boto3.client("s3")
rek = boto3.client("rekognition")
bedrock = boto3.client("bedrock-runtime")
mt = boto3.client("mediatailor")

BUCKET = os.environ["BUCKET"]
SOURCE_LOCATION_NAME = os.environ["SOURCE_LOCATION_NAME"]


def lambda_handler(event, context):

    detail = event["detail"]
    metadata = detail.get("userMetadata", {})
    original = metadata.get("original", None)
    folder = metadata.get("folder", None)

    if not folder:
        raise Exception("ERROR: no se envió 'folder' en el UserMetadata.")

    print("Carpeta:", folder)
    input_video_key = f"{original}"
    print("Input video:", input_video_key)

    rek_job = rek.start_label_detection(
        Video={"S3Object": {"Bucket": BUCKET, "Name": input_video_key}}
    )
    rek_job_id = rek_job["JobId"]

    print("Rekognition Job ID:", rek_job_id)

    # Polling
    while True:
        res = rek.get_label_detection(JobId=rek_job_id)
        status = res["JobStatus"]
        if status == "SUCCEEDED":
            break
        print("Rekognition waiting...", status)
        time.sleep(2)

    labels = res.get("Labels", [])
    print("Labels detected:", len(labels))


    print("Generating metadata via Bedrock…")

    prompt = f"""
    Based on these Rekognition labels:
    {labels}

    Generate clean JSON metadata with:
    - title
    - description
    - 5–10 tags
    - category
    IMPORTANT: Return ONLY valid JSON.
    """

    body = json.dumps({"prompt": prompt})

    bedrock_res = bedrock.invoke_model(
        modelId="anthropic.claude-3-haiku-20240307-v1:0",
        body=body,
        contentType="application/json",
        accept="application/json"
    )

    completion = bedrock_res["body"].read().decode("utf-8")
    try:
        ai_metadata = json.loads(completion)
    except:
        ai_metadata = {"error": "Could not parse AI output", "raw": completion}

    print("AI Metadata:", ai_metadata)

    # ----------------------------------------------------------------
    # 3) Build metadata.json
    # ----------------------------------------------------------------
    hls_path = f"/convert/{folder}/playlist.m3u8"
    metadata_json = {
        "video_id": folder,
        "labels": labels,
        "ai_metadata": ai_metadata,
        "playlist": f"s3://{BUCKET}{hls_path}"
    }

    metadata_key = f"metadata/{folder}/metadata.json"
    s3.put_object(
        Bucket=BUCKET,
        Key=metadata_key,
        Body=json.dumps(metadata_json),
        ContentType="application/json"
    )
   
    print("HLS path:", hls_path)

    vod_name = folder

    

    """response = mt.create_vod_source(
        SourceLocationName=SOURCE_LOCATION_NAME,
        VodSourceName=vod_name,
        HttpPackageConfigurations=[
            {
                "Type": "HLS",
                "Path": hls_path,
                "SourceGroup": "source-group-1"
            }
        ]
    )

    print("MediaTailor -> OK:", response)
    """

    return {
        "status": "ok",
        "folder": folder,
        "vodName": vod_name,
        "hls_path": hls_path
    }
