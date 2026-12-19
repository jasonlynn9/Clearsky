# Clearsky for Android

The Clearsky web app wrapped in a small Android app. The whole UI is
`app/src/main/assets/index.html`. Weather data comes straight from Open-Meteo
and the National Weather Service on the phone.

## Run it on your phone
1. Android Studio > File > Open > this folder. Let Gradle sync.
2. On the phone: Settings > About phone > tap Build number 7 times.
   Then Developer options > USB debugging on (or Wireless debugging).
3. Plug in the phone, pick it in the device menu, press Run.

## Update the UI
Replace `app/src/main/assets/index.html` with a new build and press Run again.

## Debug the page
With the phone connected, open `chrome://inspect` in Chrome on the Mac.
