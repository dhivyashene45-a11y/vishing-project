#!/bin/bash

echo "🚀 Starting Vishing Detection System Demo"

# Start backend
echo "Starting FastAPI backend..."
cd backend
python -m uvicorn main:app --host 0.0.0.0 --port 8000 &
BACKEND_PID=$!
sleep 3

# Start Flutter app (if running on device)
echo "Starting Flutter app..."
cd ../mobile
flutter run &

echo "✅ System ready for demo!"
echo "📱 Access Flutter app on your device"
echo "📡 Backend running at http://localhost:8000"
echo "📊 API docs at http://localhost:8000/docs"

# Wait for user to press Ctrl+C
wait $BACKEND_PID