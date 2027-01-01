/// Address of the Manwelich API server (api_server.py).
///
/// - Android emulator, server on the same computer:  http://10.0.2.2:8000
/// - Real phone on the same Wi-Fi: http://<address of your computer>:8000
///   (start the server with `uv run api_server.py --host 0.0.0.0`: it prints that address)
///
/// You can also change it while the app is running (the gear icon).
const String defaultServerUrl = 'https://manwelich.onrender.com';
