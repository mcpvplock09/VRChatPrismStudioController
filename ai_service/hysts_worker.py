"""Line-delimited worker for hysts/anime-face-detector in Python 3.12."""

from __future__ import annotations

import json
import sys


def main() -> int:
    try:
        import cv2
        from anime_face_detector import create_detector

        detector = create_detector("yolov3")
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}), flush=True)
        return 2

    print(json.dumps({"ok": True, "event": "ready"}), flush=True)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if request.get("command") == "exit":
                break
            image = cv2.imread(str(request.get("image") or ""))
            if image is None:
                raise ValueError("failed to read image")
            height, width = image.shape[:2]
            detections = detector(image)
            output = []
            for detection in detections:
                bbox = detection["bbox"].tolist()
                points = detection.get("keypoints")
                normalized_points = None
                if points is not None:
                    normalized_points = [
                        [
                            float(point[0]) / width,
                            float(point[1]) / height,
                            float(point[2]) if len(point) > 2 else 1.0,
                        ]
                        for point in points.tolist()
                    ]
                output.append(
                    {
                        "bbox": [
                            float(bbox[0]) / width,
                            float(bbox[1]) / height,
                            float(bbox[2]) / width,
                            float(bbox[3]) / height,
                        ],
                        "confidence": float(bbox[4]) if len(bbox) > 4 else 0.65,
                        "keypoints": normalized_points,
                    }
                )
            print(json.dumps({"ok": True, "faces": output}), flush=True)
        except Exception as exc:
            print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
