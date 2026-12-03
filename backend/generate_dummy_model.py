import os
import torch
import torch.nn as nn

# Define a standard 2D CNN matching the [Batch, Channel, MFCC_Bins, Time_Frames] shape from main.py
class VishingCNN(nn.Module):
    def __init__(self):
        super(VishingCNN, self).__init__()
        self.conv1 = nn.Conv2d(1, 16, kernel_size=3, padding=1)
        self.relu = nn.ReLU()
        self.pool = nn.MaxPool2d(2, 2)
        self.fc1 = nn.Linear(16 * 20 * 87, 64)
        self.fc2 = nn.Linear(64, 1) # Output 1 score (Logit for Sigmoid)

    def forward(self, x):
        x = self.pool(self.relu(self.conv1(x)))
        x = x.view(x.size(0), -1)
        x = self.relu(self.fc1(x))
        x = self.fc2(x)
        return x

if __name__ == "__main__":
    os.makedirs("models", exist_ok=True)
    model = VishingCNN()
    model.eval()
    
    save_path = os.path.join("models", "vishing_detector.pt")
    torch.save(model, save_path)
    print(f"✅ Successfully created initial baseline model at: {save_path}")