# SIÈCLE Golden Map — Google Maps setup (V21)

## What the public map does
- Uses the Google Maps JavaScript API for the real basemap and interactive city markers.
- Lets visitors choose one of the 21 target municipalities.
- Displays shop markers only for real distribution records with `status: "distributed"` and `publicListing: true`.
- Keeps flyers and Golden Cards as two independent layers.
- Loads Google Places photos only when a city is selected and displays required photo author attribution when Google returns one.
- Does not infer that a business received flyers just because it exists on Google Maps.

## 1. Configure Google Maps
1. Create or select a project in Google Cloud Console.
2. Enable **Maps JavaScript API** and **Places API (New)**.
3. Set up billing for the Google Maps Platform project.
4. Create a browser API key.
5. Restrict the key by website referrer to the production SIÈCLE domain(s) and your local test origin while testing (for example `http://localhost:8000/*`).
6. Restrict the key to the APIs actually used: **Maps JavaScript API** and **Places API (New)**.
7. Open `scripts/data/google-maps-config.js` and set `apiKey` to the key. Keep `mapId: 'DEMO_MAP_ID'` for local tests; create a real Map ID in Google Cloud and replace it before production if using a custom map style.

Do not commit an unrestricted API key to a public repository. A browser key is visible in the page, so website and API restrictions are essential.

## 2. Add a shop after a real distribution
Edit `data/golden-map-locations.json`. Add one object to `locations` using this structure:

```json
{
  "id": "metz-shop-001",
  "cityId": "metz",
  "zoneId": "messin",
  "storeName": "Nom public du commerce",
  "address": "Adresse exacte, Metz, France",
  "lat": 49.1193,
  "lng": 6.1757,
  "googlePlaceId": "GOOGLE_PLACE_ID_DU_COMMERCE",
  "flyersReceived": 150,
  "goldenCardsReceived": 0,
  "distributedAt": "2027-09-04",
  "status": "distributed",
  "publicListing": true
}
```

Rules:
- Only add the record after the flyers/cards have actually been handed over.
- `cityId` must match one of the city IDs handled by `scripts/events.js`.
- Use the precise shop coordinates, not the center of the city.
- `googlePlaceId` must be the real Google Place ID for the shop; it is used to retrieve its current Google Places photos.
- Set `publicListing` to `true` only after the shop has agreed to be shown publicly on the Golden Map. Otherwise leave it `false`.
- Use `status: "distributed"` only for completed deposits. Planned or pending shops must not appear as received locations.
- Keep `flyersReceived` and `goldenCardsReceived` separate. The map layer switch uses the relevant quantity only.
- Do not copy/store Google photo URLs in this file. The site requests a fresh photo URI from Google Places when needed and displays any author attribution returned by Google.

The JSON currently contains an empty `locations` list on purpose: no confirmed shop deposit has been provided yet.

## 3. Local test
Run `LANCER-TEST.bat` and open `http://localhost:8000`. The map requires a configured API key and a working network connection. Do not open `index.html` directly with `file://`.

## Important
This V21 map is a front-end integration. It reads a static JSON data file. A protected admin interface, database, audit trail and role-based publishing workflow remain part of the future connected-services phase; they are not included in this local demo.
