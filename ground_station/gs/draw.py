"""Text drawing shared by the live HUD and the post-flight HUD."""
import cv2


def outline(img, text, org, font, scale, col, thick):
    """Black-edged text. The edge is the same text shifted 2 px each way, not a thicker stroke:
    OpenCV 5 widens letters with thickness, so a thick black copy no longer lines up."""
    x, y = int(org[0]), int(org[1])
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
        cv2.putText(img, text, (x + dx, y + dy), font, scale, (0, 0, 0), thick, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), font, scale, col, thick, cv2.LINE_AA)
