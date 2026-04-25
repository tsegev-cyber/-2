import os

from curl_cffi import requests
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

VALID_DEAL_TYPES = {"השכרה": "rent", "מכירה": "forsale"}

SEARCH_ENDPOINTS = {
    "rent": "https://gw.yad2.co.il/feed-search-legacy/realestate/rent",
    "forsale": "https://gw.yad2.co.il/feed-search-legacy/realestate/forsale",
}

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9,he;q=0.8",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Referer": "https://www.yad2.co.il/",
}


def parse_number(value, name, expected_type):
    if value is None:
        return None
    try:
        return expected_type(value)
    except (ValueError, TypeError):
        raise ValueError(f"Invalid value for {name}: {value}")


def find_property_list(payload):
    if isinstance(payload, list):
        return payload

    if not isinstance(payload, dict):
        return []

    candidates = [
        payload.get("feed"),
        payload.get("items"),
        payload.get("results"),
        payload.get("realEstate"),
        payload.get("data"),
        payload.get("hits"),
        payload.get("properties"),
    ]

    for candidate in candidates:
        if isinstance(candidate, list):
            return candidate
        if isinstance(candidate, dict) and "items" in candidate and isinstance(candidate["items"], list):
            return candidate["items"]

    # Search nested dict values for a list of dicts
    for value in payload.values():
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value

    return []


def normalize_property(item):
    if not isinstance(item, dict):
        return None

    property_id = item.get("id") or item.get("entityId") or item.get("assetId")
    if not property_id:
        return None

    title = item.get("title") or item.get("headline") or item.get("subtitle") or ""
    price = item.get("price") or item.get("priceValue") or item.get("monthlyPrice") or item.get("cost")
    area = item.get("area") or item.get("city") or item.get("neighborhood") or item.get("region")
    rooms = item.get("rooms") or item.get("roomsCount") or item.get("numRooms") or item.get("bedrooms")
    size = item.get("size") or item.get("areaSize") or item.get("sqm") or item.get("squareMeters")

    image_url = None
    if item.get("image"):
        image_url = item.get("image")
    elif item.get("images") and isinstance(item.get("images"), list):
        image_url = item.get("images")[0]
    elif item.get("mainImage"):
        image_url = item.get("mainImage")
    elif item.get("media") and isinstance(item.get("media"), list):
        first_media = item.get("media")[0]
        if isinstance(first_media, dict):
            image_url = first_media.get("url") or first_media.get("imageUrl")

    external_url = f"https://yad2.co.il/item/{property_id}"

    return {
        "id": property_id,
        "title": title,
        "price": price,
        "area": area,
        "rooms": rooms,
        "size": size,
        "image_url": image_url,
        "external_url": external_url,
        "source": "יד2",
    }


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/search-yad2", methods=["GET"])
def search_yad2():
    area = request.args.get("area")
    min_price = request.args.get("min_price")
    max_price = request.args.get("max_price")
    rooms_min = request.args.get("rooms_min")
    rooms_max = request.args.get("rooms_max")
    deal_type = request.args.get("deal_type")
    property_type = request.args.get("property_type")

    if not area:
        return jsonify({"error": "Missing required parameter: area"}), 400

    if deal_type not in VALID_DEAL_TYPES:
        return jsonify({"error": "Invalid deal_type. Allowed values: השכרה, מכירה"}), 400

    try:
        min_price = parse_number(min_price, "min_price", int)
        max_price = parse_number(max_price, "max_price", int)
        rooms_min = parse_number(rooms_min, "rooms_min", float)
        rooms_max = parse_number(rooms_max, "rooms_max", float)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    endpoint = SEARCH_ENDPOINTS[VALID_DEAL_TYPES[deal_type]]

    params = {
        "topArea": area,
        "area": area,
        "city": area,
        "minRooms": rooms_min,
        "maxRooms": rooms_max,
        "minPrice": min_price,
        "maxPrice": max_price,
    }

    if property_type:
        params["propertyType"] = property_type

    try:
        response = requests.get(endpoint, params=params, headers=HEADERS, timeout=20)
    except Exception as exc:
        return jsonify({"error": "Failed to fetch data from yad2", "details": str(exc)}), 502

    if response.status_code != 200:
        return jsonify({"error": "Yad2 returned non-200 status code", "status_code": response.status_code}), 502

    try:
        payload = response.json()
    except ValueError:
        return jsonify({"error": "Invalid JSON received from yad2"}), 502

    items = find_property_list(payload)
    properties = [normalize_property(item) for item in items]
    properties = [item for item in properties if item is not None]

    return jsonify(properties)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
