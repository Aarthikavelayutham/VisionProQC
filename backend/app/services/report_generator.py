import os
import csv
from datetime import datetime, timedelta
from pathlib import Path
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.all_models import Detection, LogEntry

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

RENDER_DIR = Path("renders")
RENDER_DIR.mkdir(exist_ok=True)

def generate_pdf_report(db: Session) -> str:
    # Query details
    detections = db.query(Detection).order_by(Detection.timestamp.desc()).all()
    total_inspections = len(detections)
    defective_count = db.query(Detection).filter(Detection.status == "Defective").count()
    normal_count = total_inspections - defective_count
    pass_rate = (normal_count / total_inspections * 100) if total_inspections > 0 else 100.0

    pdf_filename = f"inspection_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    pdf_path = RENDER_DIR / pdf_filename

    # Build PDF doc
    doc = SimpleDocTemplate(str(pdf_path), pagesize=letter,
                            rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    story = []

    styles = getSampleStyleSheet()
    
    # Custom Styles
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=24,
        textColor=colors.HexColor('#0f172a'), # Slate 900
        spaceAfter=15
    )
    
    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=10,
        textColor=colors.HexColor('#64748b'), # Slate 500
        spaceAfter=30
    )

    heading_style = ParagraphStyle(
        'SectionHeading',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=14,
        textColor=colors.HexColor('#1e293b'), # Slate 800
        spaceBefore=15,
        spaceAfter=10
    )

    cell_style = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9,
        textColor=colors.HexColor('#334155')
    )

    cell_bold_style = ParagraphStyle(
        'TableCellBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9,
        textColor=colors.HexColor('#334155')
    )

    # Title & Metadata
    story.append(Paragraph("INDUSTRIAL INSPECTION SUMMARY REPORT", title_style))
    story.append(Paragraph(f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | System: VisionInspect AI", subtitle_style))
    story.append(Spacer(1, 10))

    # Summary Statistics Table
    story.append(Paragraph("Key Performance Metrics", heading_style))
    stats_data = [
        [Paragraph("Metric", cell_bold_style), Paragraph("Value", cell_bold_style)],
        [Paragraph("Total Inspected Items", cell_style), Paragraph(str(total_inspections), cell_style)],
        [Paragraph("Defective Items", cell_style), Paragraph(str(defective_count), cell_style)],
        [Paragraph("Normal/Pass Items", cell_style), Paragraph(str(normal_count), cell_style)],
        [Paragraph("Overall Pass Rate (%)", cell_style), Paragraph(f"{pass_rate:.2f}%", cell_style)]
    ]
    
    stats_table = Table(stats_data, colWidths=[200, 150])
    stats_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (1,0), colors.HexColor('#f1f5f9')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
    ]))
    story.append(stats_table)
    story.append(Spacer(1, 20))

    # Defect Table
    story.append(Paragraph("Recent Detection Log", heading_style))
    
    headers = [
        Paragraph("Timestamp", cell_bold_style),
        Paragraph("Status", cell_bold_style),
        Paragraph("Defect Type", cell_bold_style),
        Paragraph("Confidence", cell_bold_style)
    ]
    
    defect_table_data = [headers]
    for det in detections[:25]: # Limit to last 25 for printable PDF sizes
        status_color = "#ef4444" if det.status == "Defective" else "#10b981"
        status_p = Paragraph(f"<font color='{status_color}'><b>{det.status}</b></font>", cell_style)
        
        defect_table_data.append([
            Paragraph(det.timestamp.strftime("%Y-%m-%d %H:%M:%S"), cell_style),
            status_p,
            Paragraph(det.defect_type.capitalize(), cell_style),
            Paragraph(f"{det.confidence * 100:.1f}%", cell_style)
        ])
        
    defect_table = Table(defect_table_data, colWidths=[150, 100, 120, 100])
    defect_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f1f5f9')),
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(defect_table)
    
    if len(detections) > 25:
        story.append(Spacer(1, 10))
        story.append(Paragraph(f"* Showing last 25 of {len(detections)} total items in database.", subtitle_style))

    doc.build(story)
    return str(pdf_path)


def generate_csv_report(db: Session) -> str:
    detections = db.query(Detection).order_by(Detection.timestamp.desc()).all()
    
    csv_filename = f"inspection_history_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    csv_path = RENDER_DIR / csv_filename
    
    with open(csv_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["ID", "Timestamp", "Status", "Defect Type", "Confidence", "Image Path", "Bounding Box"])
        
        for det in detections:
            writer.writerow([
                det.id,
                det.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                det.status,
                det.defect_type,
                det.confidence,
                det.image_path,
                det.bounding_box
            ])
            
    return str(csv_path)


def get_daily_summary(db: Session):
    today = datetime.utcnow().date()
    start_of_day = datetime(today.year, today.month, today.day)
    end_of_day = start_of_day + timedelta(days=1)
    
    detections = db.query(Detection).filter(
        Detection.timestamp >= start_of_day,
        Detection.timestamp < end_of_day
    ).all()
    
    total = len(detections)
    defective = sum(1 for d in detections if d.status == "Defective")
    passed = total - defective
    
    # Group defects
    defect_counts = {}
    for d in detections:
        if d.status == "Defective":
            defect_counts[d.defect_type] = defect_counts.get(d.defect_type, 0) + 1
            
    return {
        "date": today.strftime("%Y-%m-%d"),
        "total_inspections": total,
        "defective_count": defective,
        "passed_count": passed,
        "pass_rate": (passed / total * 100) if total > 0 else 100.0,
        "defects_by_type": defect_counts
    }
