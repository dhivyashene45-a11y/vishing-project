from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import inch
import datetime
from ..core.timeutil import show_myt, utc_now
import io
import matplotlib.pyplot as plt
import librosa.display
import numpy as np

class ForensicReportGenerator:
    def __init__(self):
        self.styles = getSampleStyleSheet()
        self.title_style = ParagraphStyle(
            'CustomTitle',
            parent=self.styles['Heading1'],
            fontSize=24,
            spaceAfter=30
        )
        
    def generate(self, phone_number, audio_path, verdict, confidence, findings):
        """Generate PDF forensic report"""
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4)
        story = []
        
        # Title
        story.append(Paragraph("Voice Forensic Analysis Report", self.title_style))
        story.append(Spacer(1, 12))
        
        # Case info
        info_style = self.styles['Normal']
        story.append(Paragraph(f"<b>Case Reference:</b> VISHING-{datetime.datetime.utcnow().strftime('%Y%m%d-%H%M%S')}", info_style))
        story.append(Paragraph(f"<b>Phone Number:</b> {phone_number}", info_style))
        story.append(Paragraph(f"<b>Analysis Date:</b> {show_myt(utc_now())}", info_style))
        story.append(Paragraph(f"<b>Verdict:</b> {verdict}", info_style))
        story.append(Paragraph(f"<b>Confidence:</b> {confidence:.1%}", info_style))
        story.append(Spacer(1, 12))
        
        # Key Findings
        story.append(Paragraph("Key Findings", self.styles['Heading2']))
        
        if findings:
            for finding in findings:
                impact_color = colors.green if finding['impact'] > 0 else colors.red
                story.append(Paragraph(
                    f"• <font color='{impact_color}'><b>{finding['label']}:</b></font> {finding['description']}",
                    info_style
                ))
        story.append(Spacer(1, 12))
        
        # Spectrogram
        if audio_path:
            story.append(Paragraph("Voice Spectrogram Analysis", self.styles['Heading2']))
            spec_img = self._create_spectrogram(audio_path)
            story.append(Image(spec_img, width=6*inch, height=3*inch))
            story.append(Spacer(1, 12))
        
        # Summary
        story.append(Paragraph("Summary & Recommendations", self.styles['Heading2']))
        summary_text = self._generate_summary(verdict, confidence)
        story.append(Paragraph(summary_text, info_style))
        story.append(Spacer(1, 12))
        
        # Footer
        story.append(Paragraph(
            "<i>This report was generated automatically by the Vishing Detection System. "
            "For any questions regarding this analysis, contact the system administrator.</i>",
            self.styles['Italic']
        ))
        
        doc.build(story)
        buffer.seek(0)
        return buffer
    
    def _create_spectrogram(self, audio_path):
        """Create spectrogram image for report"""
        fig, ax = plt.subplots(figsize=(10, 5))
        
        # Load audio
        audio, sr = librosa.load(audio_path, sr=16000)
        
        # Create spectrogram
        D = librosa.stft(audio)
        S_db = librosa.amplitude_to_db(np.abs(D), ref=np.max)
        img = librosa.display.specshow(S_db, sr=sr, x_axis='time', y_axis='hz', ax=ax)
        ax.set_title('Voice Spectrogram')
        ax.set_xlabel('Time (seconds)')
        ax.set_ylabel('Frequency (Hz)')
        
        # Save to buffer
        buf = io.BytesIO()
        plt.tight_layout()
        plt.savefig(buf, format='png', dpi=150)
        plt.close()
        buf.seek(0)
        return buf
    
    def _generate_summary(self, verdict, confidence):
        """Generate plain language summary"""
        if verdict == 'Synthetic':
            return (
                f"The voice analysis system has determined with {confidence:.1%} confidence that "
                "this audio contains synthetic speech. This indicates a high probability that the "
                "caller was using a voice cloning or text-to-speech system. We recommend treating "
                "this call as a potential phishing attempt and not sharing any personal information."
            )
        else:
            return (
                f"The voice analysis system has determined with {confidence:.1%} confidence that "
                "this audio contains genuine human speech. While the voice appears natural, always "
                "exercise caution when receiving calls from unknown numbers."
            )