from fastapi import FastAPI, UploadFile, File, HTTPException, Form, WebSocket, WebSocketDisconnect 
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import os
import json
import re
import numpy as np
from numpy.linalg import norm
import base64
from io import BytesIO
import tempfile
import shutil
import uuid
import logging
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
import random
import hashlib
import asyncio
import sqlite3
from database import init_db, get_db_connection

# Document processing
from PyPDF2 import PdfReader
import docx

# Google GenAI
from google import genai

from dotenv import load_dotenv

# For vectorization
from gensim.models.doc2vec import Doc2Vec

# Video/Image processing for emotion analysis
import cv2
from deepface import DeepFace
import pandas as pd

from contextlib import asynccontextmanager

# PDF Generation
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image as RLImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.pdfgen import canvas

# Email
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

# ==================== LOGGING SETUP ====================
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ==================== LOAD ENVIRONMENT ====================
load_dotenv()

# Multiple API keys for parallel independent processing
API_KEYS = {
    "primary": os.getenv("GOOGLE_API_KEY_1"),
    "secondary": os.getenv("GOOGLE_API_KEY_2"),
    "tertiary": os.getenv("GOOGLE_API_KEY_3"),
    "assessment": os.getenv("GOOGLE_API_KEY_4"),
    "emotion": os.getenv("GOOGLE_API_KEY_5")
}

EMAIL_USER = os.getenv("EMAIL_USER", "your_email@gmail.com")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD", "your_app_password")

# Initialize multiple Gemini clients
genai_clients = {}
for key_name, api_key in API_KEYS.items():
    if api_key:
        genai_clients[key_name] = genai.Client(api_key=api_key)
        logger.info(f"Gemini client '{key_name}' configured successfully")
    else:
        logger.warning(f"API key '{key_name}' not found!")

# ==================== DIRECTORIES ====================
TEMP_DIR = "temp_files"
RECORDINGS_DIR = Path("recordings")
VIDEOS_DIR = Path("videos")
PROFILES_DIR = Path("profiles")
REPORTS_DIR = Path("reports")
ASSESSMENTS_DIR = Path("assessments")
EMOTION_ANALYSIS_DIR = Path("emotion_analysis")
DAILY_QUESTIONS_DIR = Path("daily_questions")

# ==================== CACHE ====================
DOC2VEC_MODEL = None
INTERVIEW_EVALUATIONS = {}
DAILY_QUESTIONS_HISTORY = {}

# ==================== QUESTION PROGRESSION ====================
QUESTION_PROGRESSION = [
    {"level": 1, "name": "HR Basic", "category": "hr", "difficulty": "easy", "weight": 0.8},
    {"level": 2, "name": "HR Behavioral", "category": "hr", "difficulty": "medium", "weight": 0.9},
    {"level": 3, "name": "Tech Simple", "category": "technical", "difficulty": "easy", "weight": 1.0},
    {"level": 4, "name": "Tech Basic", "category": "technical", "difficulty": "easy", "weight": 1.1},
    {"level": 5, "name": "Tech Intermediate", "category": "technical", "difficulty": "medium", "weight": 1.3},
    {"level": 6, "name": "Tech Advanced", "category": "technical", "difficulty": "medium", "weight": 1.4},
    {"level": 7, "name": "Tech Expert", "category": "technical", "difficulty": "hard", "weight": 1.6},
    {"level": 8, "name": "Problem Solving", "category": "technical", "difficulty": "hard", "weight": 1.7},
]

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

# ==================== LIFESPAN ====================
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Speak2HR application...")
    
    # Initialize Database
    init_db()
    
    # Create directories
    for directory in [TEMP_DIR, RECORDINGS_DIR, VIDEOS_DIR, PROFILES_DIR, 
                      REPORTS_DIR, ASSESSMENTS_DIR, EMOTION_ANALYSIS_DIR, DAILY_QUESTIONS_DIR]:
        os.makedirs(directory, exist_ok=True)
    
    active_keys = sum(1 for key in API_KEYS.values() if key)
    logger.info(f"Active API keys: {active_keys}/{len(API_KEYS)}")
    
    logger.info("Application startup complete")
    yield
    
    logger.info("Shutting down application...")
    for temp_file in os.listdir(TEMP_DIR):
        try:
            os.remove(os.path.join(TEMP_DIR, temp_file))
        except Exception as e:
            logger.error(f"Failed to clean up: {str(e)}")
    logger.info("Application shutdown complete")

# ==================== FASTAPI APP ====================
app = FastAPI(
    title="Speak2HR - AI Interview System",
    lifespan=lifespan,
    description="ML-focused interview system with DeepFace emotion analysis",
    version="3.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== WEBSOCKET MANAGER ====================
class ConnectionManager:
    def __init__(self):
        # {room_id: {user_id: websocket}}
        self.active_connections: Dict[str, Dict[str, WebSocket]] = {}

    async def connect(self, websocket: WebSocket, room_id: str, user_id: str):
        await websocket.accept()
        if room_id not in self.active_connections:
            self.active_connections[room_id] = {}
        
        # Notify others in the room
        await self.broadcast({"type": "peer-joined", "userId": user_id}, room_id, user_id)
        
        self.active_connections[room_id][user_id] = websocket
        logger.info(f"User {user_id} connected to room {room_id}")

    def disconnect(self, room_id: str, user_id: str):
        if room_id in self.active_connections:
            if user_id in self.active_connections[room_id]:
                del self.active_connections[room_id][user_id]
            if not self.active_connections[room_id]:
                del self.active_connections[room_id]
        logger.info(f"User {user_id} disconnected from room {room_id}")

    async def broadcast(self, message: dict, room_id: str, sender_id: str):
        if room_id in self.active_connections:
            for user_id, websocket in self.active_connections[room_id].items():
                if user_id != sender_id:
                    try:
                        await websocket.send_json(message)
                    except Exception as e:
                        logger.error(f"Error broadcasting to {user_id}: {e}")

manager = ConnectionManager()

# ==================== WEBSOCKET ENDPOINT ====================
@app.websocket("/ws/video/{room_id}/{user_id}")
async def video_signaling(websocket: WebSocket, room_id: str, user_id: str):
    await manager.connect(websocket, room_id, user_id)
    try:
        while True:
            data = await websocket.receive_json()
            # Signaling message format: {"type": "offer/answer/ice-candidate", "data": ...}
            await manager.broadcast(data, room_id, user_id)
    except WebSocketDisconnect:
        manager.disconnect(room_id, user_id)
    except Exception as e:
        logger.error(f"WebSocket error in room {room_id} for user {user_id}: {e}")
        manager.disconnect(room_id, user_id)

# ==================== PYDANTIC MODELS ====================

class ResumeAnalysisResponse(BaseModel):
    summary: dict
    skills: List[str]

class JobMatchRequest(BaseModel):
    resume_summary: str
    job_description: str

class JobMatchResponse(BaseModel):
    match_percentage: float
    recommendation: str

class InterviewQuestionRequest(BaseModel):
    job_description: str
    role: str
    user_id: str
    # CORRECTED: Pass structured resume data instead of raw summary
    candidate_name: Optional[str] = None
    candidate_skills: List[str]  # Extracted skills from resume
    candidate_experience_years: int  # Years of experience
    candidate_work_history: Optional[List[Dict[str, str]]] = None  # [{"company": "X", "role": "Y", "duration": "Z"}]
    num_questions: Optional[int] = 8

class InterviewQuestion(BaseModel):
    question_id: str
    question: str
    category: str
    difficulty: str
    level: int
    level_name: str
    order: int
    weight: float
    expected_keywords: Optional[List[str]] = []

class InterviewQuestionsResponse(BaseModel):
    questions: List[InterviewQuestion]
    session_id: str
    total_questions: int

class EmotionFrame(BaseModel):
    timestamp: float
    emotion: str
    confidence: float

class EmotionAnalysis(BaseModel):
    dominant_emotion: str
    emotion_distribution: Dict[str, float]
    average_confidence: float
    total_frames_analyzed: int
    emotion_timeline: List[EmotionFrame]
    engagement_score: float
    stress_indicators: List[str]

class VideoInterviewEvaluationResult(BaseModel):
    question_id: str
    question: str
    level: int
    level_name: str
    category: str
    difficulty: str
    weight: float
    transcription: str
    audio_evaluation: dict
    emotion_analysis: EmotionAnalysis
    relevance_score: float
    clarity_score: float
    confidence_score: float
    technical_accuracy_score: float
    keyword_usage_score: float
    emotion_score: float
    weighted_score: float
    session_id: str
    timestamp: str
    video_duration: float
    audio_duration: float

class SessionSummary(BaseModel):
    session_id: str
    user_id: str
    total_questions: int
    questions_answered: int
    average_score: float
    weighted_average_score: float
    category_scores: Dict[str, float]
    difficulty_scores: Dict[str, float]
    overall_emotion: str
    stress_level: str
    recommendation: str

class DailyAssessmentRequest(BaseModel):
    user_id: str
    role: str
    difficulty: str
    category: str
    num_questions: Optional[int] = 5

class DailyQuestion(BaseModel):
    question_id: str
    question: str
    category: str
    difficulty: str
    options: Optional[List[str]] = None
    question_type: str
    expected_keywords: List[str]
    time_limit_seconds: int
    correct_answer: str

class DailyAssessmentResponse(BaseModel):
    assessment_id: str
    questions: List[DailyQuestion]
    total_questions: int
    date: str

class AssessmentSubmission(BaseModel):
    assessment_id: str
    user_id: str
    answers: Dict[str, str]

class AssessmentResult(BaseModel):
    assessment_id: str
    user_id: str
    total_questions: int
    correct_answers: int
    score_percentage: float
    category_breakdown: Dict[str, dict]
    detailed_feedback: List[dict]
    improvement_areas: List[str]
    date: str

class ReportRequest(BaseModel):
    session_id: str
    user_id: str
    user_name: str
    user_email: str
    role: str
    send_email: Optional[bool] = True

class SkillGapRequest(BaseModel):
    resume_summary: str
    job_description: str

class SkillGapResponse(BaseModel):
    missing_skills: List[str]
    recommendations: List[str]
    additional_training: List[str]

class SlotBookingRequest(BaseModel):
    slot_id: str
    candidate_id: str
    candidate_name: str
    candidate_email: str
    hr_name: str
    hr_email: str
    date: str
    time: str
    duration: int

class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str
    targetRole: Optional[str] = None
    skills: Optional[List[str]] = []
    experienceYears: Optional[int] = 0

class LoginRequest(BaseModel):
    email: str
    password: str

class ForgotPasswordRequest(BaseModel):
    email: str

class ResetPasswordRequest(BaseModel):
    email: str
    verificationCode: str
    newPassword: str

class AuthResponse(BaseModel):
    user: dict
    token: str

# ==================== HELPER FUNCTIONS ====================

def get_client(client_type: str = "primary"):
    """Get appropriate Gemini client based on use case"""
    if client_type in genai_clients:
        return genai_clients[client_type]
    return genai_clients.get("primary")

def load_doc2vec_model():
    """Load and cache the Doc2Vec model"""
    global DOC2VEC_MODEL
    if DOC2VEC_MODEL is None:
        logger.info("Loading Doc2Vec model...")
        start_time = time.time()
        try:
            DOC2VEC_MODEL = Doc2Vec.load(os.path.join(os.getcwd(), "cv_job_maching.model"))
            logger.info(f"Model loaded in {time.time() - start_time:.2f} seconds")
        except Exception as e:
            logger.error(f"Error loading Doc2Vec model: {str(e)}")
            raise HTTPException(status_code=500, detail="Failed to load Doc2Vec model")
    return DOC2VEC_MODEL

def process_file(file_path):
    """Extract text from uploaded files"""
    file_extension = os.path.splitext(file_path)[1].lower()
    
    if file_extension == '.pdf':
        reader = PdfReader(file_path)
        return " ".join([page.extract_text() for page in reader.pages])
    
    elif file_extension in ['.docx', '.doc']:
        doc = docx.Document(file_path)
        return " ".join([para.text for para in doc.paragraphs])
    
    elif file_extension == '.txt':
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()
    
    else:
        raise ValueError(f"Unsupported file format: {file_extension}")

def analyze_resume(resume_text):
    """Analyze resume using Gemini"""
    client = get_client("primary")
    
    prompt = f"""
    Analyze this resume and extract key information:
    
    {resume_text}
    
    Return ONLY a valid JSON object with the following structure:
    {{
        "name": "Full name",
        "email": "Email address",
        "phone": "Phone number",
        "summary": "Brief professional summary",
        "experience_years": 0,
        "key_skills": ["skill1", "skill2", "skill3"],
        "education": ["degree1", "degree2"],
        "work_experience": [
            {{"company": "Company Name", "role": "Job Title", "duration": "Years"}}
        ],
        "certifications": ["cert1", "cert2"]
    }}
    
    Ensure strictly valid JSON format with no additional text.
    """
    
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt
    )
    
    response_text = response.text
    
    try:
        json_match = re.search(r'({[\s\S]*})', response_text)
        if json_match:
            response_text = json_match.group(1)
        response_text = re.sub(r'```json|```', '', response_text).strip()
        return json.loads(response_text)
    except Exception as e:
        logger.error(f"Failed to parse resume: {str(e)}")
        raise ValueError(f"Failed to parse resume: {str(e)}")

def clean_text(text):
    """Clean text for vectorization"""
    text = re.sub(r'[^a-zA-Z0-9\s]', '', text)
    return text.lower()

def calculate_match(resume_summary, job_description):
    """Calculate match percentage between resume and job description"""
    try:
        start_time = time.time()
        model = load_doc2vec_model()
        
        resume_processed = clean_text(resume_summary)
        jd_processed = clean_text(job_description)
        
        v1 = model.infer_vector(resume_processed.split())
        v2 = model.infer_vector(jd_processed.split())
        
        dot_product = np.dot(v1, v2)
        norm_product = norm(v1) * norm(v2)
        similarity = 100 * (dot_product / norm_product)
        
        logger.info(f"Matching completed in {time.time() - start_time:.2f} seconds")
        return round(similarity, 2)
    except Exception as e:
        logger.error(f"Match calculation error: {str(e)}")
        raise ValueError(f"Match calculation failed: {str(e)}")

def get_match_recommendation(match_percentage):
    """Get recommendation based on match percentage"""
    if match_percentage < 50:
        return "Low match - Consider improving your CV"
    elif 50 <= match_percentage < 70:
        return "Good match - Room for improvement"
    else:
        return "Excellent match - Ready to apply"

def analyze_skill_gap(resume_summary, job_description):
    """Analyze skill gap between resume and job description"""
    client = get_client("primary")
    
    prompt = f"""
    Compare this resume summary:
    
    {resume_summary}
    
    With this job description:
    
    {job_description}
    
    Identify the skill gaps and provide recommendations for the candidate.
    
    Return ONLY a valid JSON object with the following structure:
    {{
        "missing_skills": ["List of skills mentioned in the job description but not found in the resume"],
        "recommendations": ["Specific recommendations for how the candidate can address the skill gaps"],
        "additional_training": ["Suggested courses, certifications, or experiences that would help bridge the gaps"]
    }}
    
    Ensure the response is strictly valid JSON format with no additional text.
    """
    
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt
    )
    
    response_text = response.text
    
    try:
        json_match = re.search(r'({[\s\S]*})', response_text)
        if json_match:
            response_text = json_match.group(1)
        
        response_text = re.sub(r'```json|```', '', response_text).strip()
        analysis = json.loads(response_text)
        logger.info("Successfully parsed skill gap analysis JSON")
        return analysis
        
    except Exception as e:
        logger.error(f"Failed to parse skill gap analysis: {str(e)}")
        raise ValueError(f"Failed to parse skill gap analysis: {str(e)}")

def generate_unique_seed(user_id: str, date: str, category: str, attempt: int = 0):
    """Generate unique seed for question generation"""
    seed_string = f"{user_id}_{date}_{category}_{attempt}_{random.random()}"
    return hashlib.md5(seed_string.encode()).hexdigest()

async def generate_progressive_questions(
    job_description: str, 
    role: str, 
    user_id: str,
    # CORRECTED: Structured resume data instead of raw text
    candidate_skills: List[str],
    candidate_experience_years: int,
    candidate_work_history: Optional[List[Dict[str, str]]] = None,
    candidate_name: Optional[str] = None,
    num_questions: int = 8
):
    """
    Generate personalized questions based on extracted resume data + JD
    Much cleaner than passing entire resume summary
    """
    client = get_client("secondary")
    
    if num_questions < 8:
        num_questions = 8
    
    questions_per_level = num_questions // len(QUESTION_PROGRESSION)
    extra_questions = num_questions % len(QUESTION_PROGRESSION)
    
    all_questions = []
    session_id = str(uuid.uuid4())
    
    # Format work history nicely
    work_history_text = ""
    if candidate_work_history:
        work_history_text = ", ".join([
            f"{w.get('role', 'Role')} at {w.get('company', 'Company')} ({w.get('duration', 'Duration')})" 
            for w in candidate_work_history[:3]  # Top 3 roles
        ])
    
    async def generate_level_questions(idx, level_config):
        level_question_count = questions_per_level
        if idx < extra_questions:
            level_question_count += 1
            
        if level_question_count == 0:
            return idx, []
            
        seed = generate_unique_seed(user_id, datetime.now().isoformat(), level_config['name'])
        
        prompt = f"""
        Generate {level_question_count} PERSONALIZED interview questions.
        
        **CANDIDATE PROFILE:**
        Name: {candidate_name or 'Candidate'}
        Role Applied: {role}
        Skills: {', '.join(candidate_skills) if candidate_skills else 'Not specified'}
        Experience: {candidate_experience_years} years
        Recent Work: {work_history_text if work_history_text else 'Not specified'}
        
        **JOB REQUIREMENTS:**
        {job_description[:500]}...
        
        **QUESTION LEVEL:**
        Level {level_config['level']}: {level_config['name']}
        Category: {level_config['category'].upper()}
        Difficulty: {level_config['difficulty'].upper()}
        
        Uniqueness Seed: {seed}
        
        **KEY INSTRUCTIONS:**
        1. Create questions that test BOTH candidate's skills AND job requirements
        2. For technical questions: Focus on candidate's skills ({', '.join(candidate_skills[:3]) if len(candidate_skills) >= 3 else ', '.join(candidate_skills)})
        3. For HR questions: Reference their {candidate_experience_years} years of experience
        4. Make questions specific to this candidate's background
        5. Questions should prepare them for THIS specific role
        """
        
        if level_config['level'] == 1:
            prompt += f"""
        
        **Level 1 - HR Basic:**
        - Ask about their background and {candidate_experience_years} years in the field
        - Why they're interested in {role}
        - Career goals related to this position
        Example: "With your {candidate_experience_years} years of experience, what motivated you to apply for this {role} position?"
        """
        elif level_config['level'] == 2:
            prompt += f"""
        
        **Level 2 - HR Behavioral (STAR method):**
        - Situations from their work history: {work_history_text}
        - How they've used their skills: {', '.join(candidate_skills[:2]) if len(candidate_skills) >= 2 else ', '.join(candidate_skills)}
        - Team collaboration scenarios
        Example: "Tell me about a time when you used {candidate_skills[0] if candidate_skills else 'your technical skills'} to solve a complex problem"
        """
        elif level_config['level'] == 3:
            prompt += f"""
        
        **Level 3 - Tech Simple:**
        - Basic concepts of their listed skills: {', '.join(candidate_skills[:3]) if len(candidate_skills) >= 3 else ', '.join(candidate_skills)}
        - Fundamental questions about JD requirements
        - Definitions they should know
        Example: "Explain the basics of {candidate_skills[0] if candidate_skills else 'a key technology'} and how you've applied it"
        """
        elif level_config['level'] == 4:
            prompt += f"""
        
        **Level 4 - Tech Basic:**
        - Implementation questions for: {', '.join(candidate_skills[:3]) if len(candidate_skills) >= 3 else ', '.join(candidate_skills)}
        - Simple coding/tool usage from their stack
        - JD requirements they claim to have
        Example: "How would you implement [JD feature] using {candidate_skills[0] if candidate_skills else 'your technology'}?"
        """
        elif level_config['level'] == 5:
            prompt += f"""
        
        **Level 5 - Tech Intermediate:**
        - Practical problems combining: {', '.join(candidate_skills[:2]) if len(candidate_skills) >= 2 else ', '.join(candidate_skills)}
        - Algorithm questions for their tech stack
        - Real scenarios from the job description
        Example: "Design a solution for [JD scenario] using {candidate_skills[0] if candidate_skills else 'your expertise'}"
        """
        elif level_config['level'] == 6:
            prompt += f"""
        
        **Level 6 - Tech Advanced:**
        - Advanced concepts in: {', '.join(candidate_skills[:3]) if len(candidate_skills) >= 3 else ', '.join(candidate_skills)}
        - System design for JD requirements
        - Performance optimization
        Example: "Design a scalable architecture using {candidate_skills[0] if candidate_skills else 'your skills'} for [JD requirement]"
        """
        elif level_config['level'] == 7:
            prompt += f"""
        
        **Level 7 - Tech Expert:**
        - Complex system design with: {', '.join(candidate_skills[:2]) if len(candidate_skills) >= 2 else ', '.join(candidate_skills)}
        - Scalability for {candidate_experience_years}+ year experience level
        - Trade-offs in technologies they know
        Example: "How would you architect [complex JD feature] leveraging your {candidate_experience_years} years with {candidate_skills[0] if candidate_skills else 'technology'}?"
        """
        elif level_config['level'] == 8:
            prompt += f"""
        
        **Level 8 - Expert Problem Solving:**
        - Expert-level scenarios for {role} using their skills: {', '.join(candidate_skills[:3]) if len(candidate_skills) >= 3 else ', '.join(candidate_skills)}
        - Strategic decisions at {candidate_experience_years}+ year level
        - Complex real-world JD problems
        Example: "Given your expertise in {candidate_skills[0] if candidate_skills else 'your field'}, solve [complex business problem from JD]"
        """
        
        prompt += f"""
        
        **OUTPUT FORMAT:**
        Return ONLY valid JSON array with {level_question_count} questions:
        [
            {{
                "question": "Personalized question here",
                "expected_keywords": ["keyword1", "keyword2", "keyword3"]
            }}
        ]
        
        **QUALITY CHECKS:**
        ✓ Reference candidate's actual skills from: {', '.join(candidate_skills)}
        ✓ Consider their {candidate_experience_years} years of experience
        ✓ Align with {role} requirements from JD
        ✓ NOT generic - should be specific to THIS candidate
        """
        
        try:
            response = await asyncio.to_thread(
                client.models.generate_content_stream,
                model=GEMINI_MODEL,
                contents=prompt,
                config=genai.types.GenerateContentConfig(response_mime_type="application/json", temperature=0.7)
            )
            
            # Aggregate chunks for JSON parsing (pseudo-streaming for backend processing before DB dispatch)
            response_text = ""
            for chunk in response:
                response_text += chunk.text
                
            json_match = re.search(r'(\[.*\])', response_text.replace('\n', ' '), re.DOTALL)
            level_questions = json.loads(json_match.group(0)) if json_match else json.loads(response_text)
            
            processed = []
            for q_idx, q in enumerate(level_questions):
                question_id = f"{session_id}_{level_config['level']}_{q_idx}"
                processed.append({
                    "question_id": question_id,
                    "question": q["question"],
                    "category": level_config["category"],
                    "difficulty": level_config["difficulty"],
                    "level": level_config["level"],
                    "level_name": level_config["name"],
                    "weight": level_config["weight"],
                    "expected_keywords": q.get("expected_keywords", [])
                })
            return idx, processed
        except Exception as e:
            logger.error(f"Error generating questions for level {level_config['level']}: {str(e)}")
            return idx, []

    level_results = await asyncio.gather(*(generate_level_questions(idx, level_config) for idx, level_config in enumerate(QUESTION_PROGRESSION)))
    
    # Sort by original level order
    level_results.sort(key=lambda x: x[0])
    for _, questions in level_results:
        for q in questions:
            q["order"] = len(all_questions) + 1
            all_questions.append(q)
    
    return all_questions, session_id

def extract_frames_from_video(video_path: str, fps: int = 2):
    """Extract frames from video for emotion analysis"""
    cap = cv2.VideoCapture(str(video_path))
    frames = []
    timestamps = []
    
    frame_rate = int(cap.get(cv2.CAP_PROP_FPS))
    frame_interval = max(1, frame_rate // fps)
    
    frame_count = 0
    extracted_count = 0
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        
        if frame_count % frame_interval == 0:
            frames.append(frame)
            timestamps.append(frame_count / frame_rate)
            extracted_count += 1
        
        frame_count += 1
    
    cap.release()
    logger.info(f"Extracted {extracted_count} frames from video")
    
    return frames, timestamps

def analyze_emotions_in_video(video_path: str):
    """Analyze emotions using DeepFace"""
    try:
        frames, timestamps = extract_frames_from_video(video_path, fps=2)
        
        if not frames:
            raise ValueError("No frames extracted from video")
        
        emotion_results = []
        valid_analysis_count = 0
        
        for idx, frame in enumerate(frames):
            try:
                analysis = DeepFace.analyze(
                    frame,
                    actions=['emotion'],
                    enforce_detection=False,
                    detector_backend='opencv'
                )
                
                if isinstance(analysis, list):
                    analysis = analysis[0]
                
                emotion_data = analysis.get('emotion', {})
                dominant_emotion = analysis.get('dominant_emotion', 'neutral')
                
                emotion_results.append({
                    'timestamp': timestamps[idx],
                    'emotion': dominant_emotion,
                    'scores': emotion_data,
                    'confidence': max(emotion_data.values()) if emotion_data else 0.0
                })
                
                valid_analysis_count += 1
                
            except Exception as e:
                logger.warning(f"Could not analyze frame {idx}: {str(e)}")
                emotion_results.append({
                    'timestamp': timestamps[idx],
                    'emotion': 'neutral',
                    'scores': {'neutral': 1.0},
                    'confidence': 0.5
                })
        
        if valid_analysis_count == 0:
            raise ValueError("Could not analyze any frames successfully")
        
        emotion_counts = {}
        total_confidence = 0
        emotion_timeline = []
        
        for result in emotion_results:
            emotion = result['emotion']
            emotion_counts[emotion] = emotion_counts.get(emotion, 0) + 1
            total_confidence += result['confidence']
            
            emotion_timeline.append({
                'timestamp': result['timestamp'],
                'emotion': emotion,
                'confidence': result['confidence']
            })
        
        dominant_emotion = max(emotion_counts, key=emotion_counts.get)
        
        total_frames = len(emotion_results)
        emotion_distribution = {
            emotion: count / total_frames 
            for emotion, count in emotion_counts.items()
        }
        
        positive_emotions = ['happy', 'surprise']
        negative_emotions = ['sad', 'angry', 'fear', 'disgust']
        
        positive_score = sum(emotion_distribution.get(e, 0) for e in positive_emotions)
        negative_score = sum(emotion_distribution.get(e, 0) for e in negative_emotions)
        neutral_score = emotion_distribution.get('neutral', 0)
        
        engagement_score = (positive_score * 1.0) + (neutral_score * 0.5) - (negative_score * 0.3)
        engagement_score = max(0.0, min(1.0, engagement_score))
        
        stress_indicators = []
        if emotion_distribution.get('fear', 0) > 0.2:
            stress_indicators.append("High fear/anxiety detected")
        if emotion_distribution.get('angry', 0) > 0.15:
            stress_indicators.append("Signs of frustration")
        if negative_score > 0.4:
            stress_indicators.append("High negative emotion ratio")
        
        return {
            'dominant_emotion': dominant_emotion,
            'emotion_distribution': emotion_distribution,
            'average_confidence': total_confidence / total_frames,
            'total_frames_analyzed': total_frames,
            'emotion_timeline': emotion_timeline,
            'engagement_score': engagement_score,
            'stress_indicators': stress_indicators
        }
        
    except Exception as e:
        logger.error(f"Error in emotion analysis: {str(e)}")
        return {
            'dominant_emotion': 'neutral',
            'emotion_distribution': {'neutral': 1.0},
            'average_confidence': 0.5,
            'total_frames_analyzed': 0,
            'emotion_timeline': [],
            'engagement_score': 0.5,
            'stress_indicators': ['Could not perform detailed analysis']
        }

def calculate_keyword_usage(transcription: str, expected_keywords: List[str]) -> float:
    """Calculate keyword usage score"""
    if not expected_keywords:
        return 0.7
    
    transcription_lower = transcription.lower()
    matches = sum(1 for keyword in expected_keywords if keyword.lower() in transcription_lower)
    
    return min(matches / len(expected_keywords), 1.0)

async def evaluate_audio_response(question: str, transcription: str, difficulty: str, category: str, expected_keywords: List[str]):
    """Evaluate audio response using Gemini"""
    client = get_client("tertiary")
    
    prompt = f"""
    Evaluate this interview response:
    
    Question ({difficulty.upper()} {category.upper()}): "{question}"
    
    Candidate's Response: "{transcription}"
    
    Expected Keywords: {', '.join(expected_keywords)}
    
    Provide evaluation with scores (0.0 to 1.0) for:
    1. Relevance - How well the answer addresses the question
    2. Clarity - How clear and well-structured the answer is
    3. Confidence - Perceived confidence in the response
    4. Technical Accuracy - Correctness of technical content
    
    Return ONLY valid JSON:
    {{
        "relevance": 0.8,
        "clarity": 0.7,
        "confidence": 0.9,
        "technical_accuracy": 0.85,
        "strengths": ["point1", "point2"],
        "improvements": ["point1", "point2"],
        "overall_feedback": "Brief feedback"
    }}
    """
    
    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=GEMINI_MODEL,
            contents=prompt,
            config=genai.types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2)
        )
        
        response_text = response.text
        json_match = re.search(r'({[\s\S]*})', response_text)
        
        if json_match:
            response_text = json_match.group(1)
        
        response_text = re.sub(r'```json|```', '', response_text).strip()
        evaluation = json.loads(response_text)
        
        return evaluation
        
    except Exception as e:
        logger.error(f"Audio evaluation error: {str(e)}")
        return {
            "relevance": 0.5,
            "clarity": 0.5,
            "confidence": 0.5,
            "technical_accuracy": 0.5,
            "strengths": [],
            "improvements": ["Could not evaluate properly"],
            "overall_feedback": "Evaluation failed"
        }

def map_emotion_to_score(emotion_analysis: dict) -> float:
    """Map emotion analysis to a score"""
    emotion_weights = {
        'happy': 1.0,
        'surprise': 0.8,
        'neutral': 0.6,
        'sad': 0.3,
        'fear': 0.2,
        'angry': 0.1,
        'disgust': 0.2
    }
    
    emotion_dist = emotion_analysis.get('emotion_distribution', {})
    emotion_score = sum(
        emotion_dist.get(emotion, 0) * weight 
        for emotion, weight in emotion_weights.items()
    )
    
    engagement = emotion_analysis.get('engagement_score', 0.5)
    
    final_score = (emotion_score * 0.6) + (engagement * 0.4)
    return min(1.0, max(0.0, final_score))


# In-memory cache for assessment generation to ensure sub-3s response times
ASSESSMENT_CACHE = {}
CACHE_EXPIRY_HOURS = 24

async def generate_daily_questions(user_id: str, role: str, difficulty: str, category: str, num_questions: int = 5):
    """Generate unique daily assessment questions with caching for speed optimization"""
    # 1. Check cache first for this role/difficulty/category combo
    cache_key = f"{role}_{difficulty}_{category}"
    current_time = datetime.now()
    
    if cache_key in ASSESSMENT_CACHE:
        cache_entry = ASSESSMENT_CACHE[cache_key]
        if (current_time - cache_entry['timestamp']).total_seconds() < (CACHE_EXPIRY_HOURS * 3600):
            cached_questions = cache_entry['questions']
            if len(cached_questions) >= num_questions:
                # Randomly sample from cache to maintain uniqueness per user
                selected_q = random.sample(cached_questions, num_questions)
                assessment_id = str(uuid.uuid4())
                
                processed_questions = []
                for idx, q in enumerate(selected_q):
                    q_copy = q.copy()
                    q_copy["question_id"] = f"{assessment_id}_{idx}"
                    processed_questions.append(q_copy)
                
                logger.info(f"Loaded {num_questions} assessment questions from fast cache for {cache_key}")
                return processed_questions, assessment_id

    # 2. If not in cache or expired, generate via LLM (batch generating more to populate cache)
    client = get_client("assessment")
    
    history_file = DAILY_QUESTIONS_DIR / f"{user_id}_history.json"
    question_history = []
    
    if history_file.exists():
        with open(history_file, 'r') as f:
            question_history = json.load(f)
    
    today = datetime.now().strftime("%Y-%m-%d")
    seed = generate_unique_seed(user_id, today, category, len(question_history))
    
    category_context = ""
    if category == "hr":
        category_context = "HR and behavioral questions about teamwork, communication, problem-solving"
    elif category == "technical":
        category_context = f"Technical questions related to {role} role, including programming, tools, concepts"
    else:
        category_context = f"Mix of HR behavioral and technical questions for {role} role"
    
    prompt = f"""
    Generate 50 UNIQUE daily assessment questions for:
    Role: {role}
    Difficulty: {difficulty.upper()}
    Category: {category_context}

    Uniqueness Seed: {seed}
    Date: {today}

    IMPORTANT: These questions should be DIFFERENT from standard questions.
    Avoid these previously asked topics: {', '.join(question_history[-20:]) if question_history else 'None'}

    Generate questions in different formats:
    - 40% Multiple Choice (4 options)
    - 30% Short Answer (2-3 sentences expected)
    - 30% Scenario-based (problem-solving)

    Return ONLY valid JSON array:
    [
        {{
            "question": "Question text",
            "question_type": "mcq" or "short_answer" or "scenario",
            "options": ["A", "B", "C", "D"] (only for mcq),
            "correct_answer": "Correct option or key points",
            "expected_keywords": ["keyword1", "keyword2"],
            "time_limit_seconds": 60,
            "category": "hr" or "technical"
        }}
    ]
    """
    
    try:
        response = await asyncio.to_thread(
            client.models.generate_content,
            model=GEMINI_MODEL,
            contents=prompt,
            config=genai.types.GenerateContentConfig(response_mime_type="application/json", temperature=0.7)
        )
        
        response_text = response.text
        json_match = re.search(r'(\[.*\])', response_text.replace('\n', ' '), re.DOTALL)
        
        if json_match:
            questions = json.loads(json_match.group(0))
        else:
            questions = json.loads(response_text)
        
        assessment_id = str(uuid.uuid4())
        processed_questions = []
        
        for idx, q in enumerate(questions):
            question_id = f"{assessment_id}_{idx}"
            
            processed_questions.append({
                "question_id": question_id,
                "question": q["question"],
                "category": q.get("category", category),
                "difficulty": difficulty,
                "options": q.get("options"),
                "question_type": q.get("question_type", "short_answer"),
                "expected_keywords": q.get("expected_keywords", []),
                "time_limit_seconds": q.get("time_limit_seconds", 60),
                "correct_answer": q.get("correct_answer", "")
            })
            
        
        # Save ALL processed questions to cache
        ASSESSMENT_CACHE[cache_key] = {
            'timestamp': datetime.now(),
            'questions': processed_questions
        }
        logger.info(f"Populated cache for {cache_key} with {len(processed_questions)} questions")
        
        # Return only the requested number of questions
        selected_q = random.sample(processed_questions, min(num_questions, len(processed_questions)))
        final_questions = []
        for idx, q in enumerate(selected_q):
            q_copy = q.copy()
            q_copy["question_id"] = f"{assessment_id}_{idx}"
            final_questions.append(q_copy)
            question_history.append(q_copy["question"][:50])
        
        with open(history_file, 'w') as f:
            json.dump(question_history[-100:], f)
        
        return final_questions, assessment_id
        
    except Exception as e:
        logger.error(f"Error generating daily questions: {str(e)}")
        raise ValueError(f"Failed to generate questions: {str(e)}")

async def evaluate_daily_assessment(assessment_id: str, user_id: str, answers: Dict[str, str]):
    """Evaluate daily assessment submission"""
    client = get_client("assessment")
    
    assessment_file = ASSESSMENTS_DIR / f"{assessment_id}.json"
    
    if not assessment_file.exists():
        raise ValueError("Assessment not found")
    
    with open(assessment_file, 'r') as f:
        assessment_data = json.load(f)
    
    questions = assessment_data['questions']
    
    detailed_feedback = []
    correct_count = 0
    category_scores = {}
    
    async def evaluate_single_question(question):
        q_id = question['question_id']
        user_answer = answers.get(q_id, "")
        
        if question['question_type'] == 'mcq':
            is_correct = user_answer.strip().lower() == question['correct_answer'].strip().lower()
            score = 1.0 if is_correct else 0.0
            feedback_text = "Correct!" if is_correct else f"Incorrect. Correct answer: {question['correct_answer']}"
            return question, user_answer, is_correct, score, feedback_text
            
        eval_prompt = f"""
        Question: {question['question']}
        Expected Keywords: {', '.join(question['expected_keywords'])}
        User's Answer: {user_answer}
        
        Evaluate the answer and return JSON:
        {{
            "score": 0.0 to 1.0,
            "is_correct": true/false,
            "feedback": "Brief feedback",
            "keyword_matches": ["matched keywords"]
        }}
        """
        try:
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=GEMINI_MODEL,
                contents=eval_prompt,
                config=genai.types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2)
            )
            response_text = response.text
            json_match = re.search(r'({[\s\S]*})', response_text)
            eval_result = json.loads(json_match.group(1)) if json_match else {"score": 0.5, "is_correct": False, "feedback": "Could not evaluate", "keyword_matches": []}
            return question, user_answer, eval_result.get('is_correct', False), eval_result.get('score', 0.5), eval_result.get('feedback', 'No feedback')
        except Exception as e:
            logger.error(f"Error evaluating answer: {str(e)}")
            return question, user_answer, False, 0.5, "Evaluation failed"

    eval_results = await asyncio.gather(*(evaluate_single_question(q) for q in questions))
    
    for question, user_answer, is_correct, score, feedback_text in eval_results:
        if is_correct:
            correct_count += 1
            
        cat = question['category']
        if cat not in category_scores:
            category_scores[cat] = {'total': 0, 'score': 0, 'count': 0}
            
        category_scores[cat]['total'] += 1
        category_scores[cat]['score'] += score
        category_scores[cat]['count'] += 1
        
        detailed_feedback.append({
            'question': question['question'],
            'your_answer': user_answer,
            'score': score,
            'feedback': feedback_text,
            'category': question['category'],
            'difficulty': question['difficulty']
        })
    
    total_questions = len(questions)
    score_percentage = (correct_count / total_questions) * 100 if total_questions > 0 else 0
    
    category_breakdown = {}
    for cat, data in category_scores.items():
        category_breakdown[cat] = {
            'total_questions': data['total'],
            'average_score': data['score'] / data['count'] if data['count'] > 0 else 0,
            'percentage': (data['score'] / data['count']) * 100 if data['count'] > 0 else 0
        }
    
    improvement_areas = []
    for cat, breakdown in category_breakdown.items():
        if breakdown['percentage'] < 70:
            improvement_areas.append(f"Focus on {cat} questions - current score: {breakdown['percentage']:.1f}%")
    
    if not improvement_areas:
        improvement_areas.append("Great job! Keep practicing")
    
    return {
        'assessment_id': assessment_id,
        'user_id': user_id,
        'total_questions': total_questions,
        'correct_answers': correct_count,
        'score_percentage': score_percentage,
        'category_breakdown': category_breakdown,
        'detailed_feedback': detailed_feedback,
        'improvement_areas': improvement_areas,
        'date': datetime.now().isoformat()
    }

# ==================== PDF & EMAIL - Same as before ====================
# ==================== PDF GENERATION FUNCTIONS ====================

def generate_comprehensive_report(session_id: str, user_name: str, user_email: str, role: str):
    """Generate comprehensive PDF report"""
    evaluations = INTERVIEW_EVALUATIONS.get(session_id, [])
    
    if not evaluations:
        raise ValueError("No evaluations found for this session")
    
    pdf_filename = f"interview_report_{session_id}_{int(time.time())}.pdf"
    pdf_path = REPORTS_DIR / pdf_filename
    
    doc = SimpleDocTemplate(str(pdf_path), pagesize=letter)
    story = []
    styles = getSampleStyleSheet()
    
    # Custom styles
    title_style = ParagraphStyle(
        'CustomTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=colors.HexColor('#1a237e'),
        spaceAfter=30,
        alignment=TA_CENTER
    )
    
    heading_style = ParagraphStyle(
        'CustomHeading',
        parent=styles['Heading2'],
        fontSize=16,
        textColor=colors.HexColor('#283593'),
        spaceAfter=12,
        spaceBefore=12
    )
    
    # Title
    story.append(Paragraph("Speak2HR - Interview Performance Report", title_style))
    story.append(Spacer(1, 0.3*inch))
    
    # Candidate Info
    story.append(Paragraph("Candidate Information", heading_style))
    candidate_data = [
        ['Name:', user_name],
        ['Role:', role],
        ['Date:', datetime.now().strftime('%Y-%m-%d %H:%M')],
        ['Session ID:', session_id],
        ['Total Questions:', str(len(evaluations))]
    ]
    
    candidate_table = Table(candidate_data, colWidths=[2*inch, 4*inch])
    candidate_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#e8eaf6')),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey)
    ]))
    story.append(candidate_table)
    story.append(Spacer(1, 0.3*inch))
    
    # Overall Performance
    story.append(Paragraph("Overall Performance Summary", heading_style))
    
    avg_relevance = sum(e['relevance_score'] for e in evaluations) / len(evaluations)
    avg_clarity = sum(e['clarity_score'] for e in evaluations) / len(evaluations)
    avg_confidence = sum(e['confidence_score'] for e in evaluations) / len(evaluations)
    avg_technical = sum(e['technical_accuracy_score'] for e in evaluations) / len(evaluations)
    avg_keyword = sum(e['keyword_usage_score'] for e in evaluations) / len(evaluations)
    avg_emotion = sum(e['emotion_score'] for e in evaluations) / len(evaluations)
    avg_weighted = sum(e['weighted_score'] for e in evaluations) / len(evaluations)
    
    # Collect all emotions
    all_emotions = [e['emotion_analysis']['dominant_emotion'] for e in evaluations]
    emotion_counts = {}
    for emotion in all_emotions:
        emotion_counts[emotion] = emotion_counts.get(emotion, 0) + 1
    overall_emotion = max(emotion_counts, key=emotion_counts.get)
    
    summary_data = [
        ['Metric', 'Score', 'Rating'],
        ['Relevance', f'{avg_relevance:.2f}', get_rating(avg_relevance)],
        ['Clarity', f'{avg_clarity:.2f}', get_rating(avg_clarity)],
        ['Confidence', f'{avg_confidence:.2f}', get_rating(avg_confidence)],
        ['Technical Accuracy', f'{avg_technical:.2f}', get_rating(avg_technical)],
        ['Keyword Usage', f'{avg_keyword:.2f}', get_rating(avg_keyword)],
        ['Emotion/Engagement', f'{avg_emotion:.2f}', get_rating(avg_emotion)],
        ['Weighted Score', f'{avg_weighted:.2f}', get_rating(avg_weighted)],
    ]
    
    summary_table = Table(summary_data, colWidths=[2.5*inch, 1.5*inch, 1.5*inch])
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#3f51b5')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTSIZE', (0, 1), (-1, -1), 10),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 0.2*inch))
    
    # Overall Emotion
    story.append(Paragraph(f"<b>Overall Dominant Emotion:</b> {overall_emotion.upper()}", styles['BodyText']))
    story.append(Spacer(1, 0.3*inch))
    
    # Question-by-Question Analysis
    story.append(PageBreak())
    story.append(Paragraph("Detailed Question-by-Question Analysis", heading_style))
    
    for idx, evaluation in enumerate(evaluations, 1):
        question_heading = f"Question {idx} - Level {evaluation['level']}: {evaluation['level_name']} ({evaluation['difficulty'].upper()})"
        story.append(Paragraph(question_heading, 
                              ParagraphStyle('QuestionHeading', parent=styles['Heading3'], 
                                           textColor=colors.HexColor('#5c6bc0'))))
        
        story.append(Paragraph(f"<b>Q:</b> {evaluation['question']}", styles['BodyText']))
        story.append(Spacer(1, 0.1*inch))
        
        # Scores table
        question_scores = [
            ['Metric', 'Score'],
            ['Relevance', f"{evaluation['relevance_score']:.2f}"],
            ['Clarity', f"{evaluation['clarity_score']:.2f}"],
            ['Confidence', f"{evaluation['confidence_score']:.2f}"],
            ['Technical Accuracy', f"{evaluation['technical_accuracy_score']:.2f}"],
            ['Keyword Usage', f"{evaluation['keyword_usage_score']:.2f}"],
            ['Emotion Score', f"{evaluation['emotion_score']:.2f}"],
            ['Weighted Score', f"{evaluation['weighted_score']:.2f}"]
        ]
        
        question_table = Table(question_scores, colWidths=[2*inch, 1.5*inch])
        question_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#7986cb')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))
        story.append(question_table)
        story.append(Spacer(1, 0.15*inch))
        
        # Emotion Analysis
        emotion_analysis = evaluation['emotion_analysis']
        story.append(Paragraph(f"<b>Dominant Emotion:</b> {emotion_analysis['dominant_emotion'].upper()}", styles['BodyText']))
        story.append(Paragraph(f"<b>Engagement Score:</b> {emotion_analysis['engagement_score']:.2f}", styles['BodyText']))
        
        if emotion_analysis['stress_indicators']:
            story.append(Paragraph("<b>Stress Indicators:</b>", styles['BodyText']))
            for indicator in emotion_analysis['stress_indicators']:
                story.append(Paragraph(f"• {indicator}", styles['BodyText']))
        
        story.append(Spacer(1, 0.15*inch))
        
        # Transcription
        story.append(Paragraph("<b>Your Response:</b>", styles['BodyText']))
        transcription_text = evaluation['transcription'][:500] + "..." if len(evaluation['transcription']) > 500 else evaluation['transcription']
        story.append(Paragraph(transcription_text, styles['BodyText']))
        story.append(Spacer(1, 0.15*inch))
        
        # Feedback
        audio_eval = evaluation['audio_evaluation']
        
        if audio_eval.get('strengths'):
            story.append(Paragraph("<b>Strengths:</b>", styles['BodyText']))
            for strength in audio_eval['strengths']:
                story.append(Paragraph(f"• {strength}", styles['BodyText']))
            story.append(Spacer(1, 0.1*inch))
        
        if audio_eval.get('improvements'):
            story.append(Paragraph("<b>Areas for Improvement:</b>", styles['BodyText']))
            for improvement in audio_eval['improvements']:
                story.append(Paragraph(f"• {improvement}", styles['BodyText']))
            story.append(Spacer(1, 0.1*inch))
        
        story.append(Spacer(1, 0.2*inch))
    
    # Final Recommendations
    story.append(PageBreak())
    story.append(Paragraph("Final Recommendations & Next Steps", heading_style))
    
    recommendations = generate_recommendations(avg_weighted, evaluations, overall_emotion)
    for rec in recommendations:
        story.append(Paragraph(f"• {rec}", styles['BodyText']))
        story.append(Spacer(1, 0.1*inch))
    
    # Build PDF
    doc.build(story)
    logger.info(f"PDF report generated: {pdf_path}")
    
    return pdf_filename

def get_rating(score):
    """Convert score to rating"""
    if score >= 0.85:
        return "Excellent"
    elif score >= 0.75:
        return "Good"
    elif score >= 0.60:
        return "Average"
    else:
        return "Needs Improvement"

def generate_recommendations(overall_score, evaluations, overall_emotion):
    """Generate personalized recommendations"""
    recommendations = []
    
    # Analyze weak areas
    avg_relevance = sum(e['relevance_score'] for e in evaluations) / len(evaluations)
    avg_clarity = sum(e['clarity_score'] for e in evaluations) / len(evaluations)
    avg_confidence = sum(e['confidence_score'] for e in evaluations) / len(evaluations)
    avg_technical = sum(e['technical_accuracy_score'] for e in evaluations) / len(evaluations)
    avg_keyword = sum(e['keyword_usage_score'] for e in evaluations) / len(evaluations)
    avg_emotion = sum(e['emotion_score'] for e in evaluations) / len(evaluations)
    
    # Score-based recommendations
    if avg_relevance < 0.7:
        recommendations.append("Focus on directly answering the question. Practice the STAR method for behavioral questions.")
    
    if avg_clarity < 0.7:
        recommendations.append("Structure your answers more clearly. Use frameworks like 'First, Second, Finally'.")
    
    if avg_confidence < 0.7:
        recommendations.append("Build confidence through mock interviews. Practice speaking clearly and assertively.")
    
    if avg_technical < 0.7:
        recommendations.append("Strengthen technical knowledge. Review fundamental concepts and practice coding problems.")
    
    if avg_keyword < 0.6:
        recommendations.append("Use more relevant technical terminology. Study industry-specific vocabulary.")
    
    # Emotion-based recommendations
    if avg_emotion < 0.6:
        recommendations.append("Work on managing interview stress. Practice relaxation techniques before answering.")
    
    if overall_emotion in ['fear', 'sad', 'angry']:
        recommendations.append("Consider practicing positive visualization and confidence-building exercises.")
    
    # Check for stress indicators
    high_stress_count = sum(1 for e in evaluations if len(e['emotion_analysis']['stress_indicators']) > 0)
    if high_stress_count > len(evaluations) * 0.5:
        recommendations.append("High stress detected in multiple responses. Practice breathing exercises and meditation.")
    
    # Level progression analysis
    level_scores = {}
    for e in evaluations:
        level = e['level']
        if level not in level_scores:
            level_scores[level] = []
        level_scores[level].append(e['weighted_score'])
    
    # Check if candidate struggled with higher levels
    if len(level_scores) >= 5:
        high_level_scores = [score for level, scores in level_scores.items() if level >= 5 for score in scores]
        if high_level_scores and sum(high_level_scores) / len(high_level_scores) < 0.65:
            recommendations.append("Focus on advanced topics and complex problem-solving. Take online courses in specialized areas.")
    
    # Overall performance
    if overall_score >= 0.85:
        recommendations.append("Excellent performance! You're well-prepared. Keep practicing to maintain consistency.")
    elif overall_score >= 0.75:
        recommendations.append("Good performance overall. Address the specific areas mentioned above to reach excellence.")
    else:
        recommendations.append("Consider more preparation and practice. Work with a mentor or take interview prep courses.")
    
    return recommendations if recommendations else ["Keep up the good work and continue practicing!"]

def send_email_with_report(user_email: str, user_name: str, pdf_path: Path):
    """Send email with PDF report attached"""
    try:
        msg = MIMEMultipart()
        msg['From'] = EMAIL_USER
        msg['To'] = user_email
        msg['Subject'] = f"Your Speak2HR Interview Report - {datetime.now().strftime('%Y-%m-%d')}"
        
        body = f"""
        Dear {user_name},
        
        Thank you for completing your Speak2HR AI interview!
        
        Please find attached your comprehensive performance report. This report includes:
        - Overall performance summary with scores
        - Question-by-question detailed analysis
        - Emotion and engagement analysis from video
        - Personalized recommendations for improvement
        
        We hope this feedback helps you improve your interview skills and land your dream job!
        
        Best regards,
        Speak2HR Team
        """
        
        msg.attach(MIMEText(body, 'plain'))
        
        # Attach PDF
        with open(pdf_path, 'rb') as f:
            part = MIMEBase('application', 'octet-stream')
            part.set_payload(f.read())
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', f'attachment; filename={pdf_path.name}')
            msg.attach(part)
        
        # Send email
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASSWORD)
        text = msg.as_string()
        server.sendmail(EMAIL_USER, user_email, text)
        server.quit()
        
        logger.info(f"Email sent successfully to {user_email}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to send email: {str(e)}")
        return False

def send_slot_booking_email(candidate_email: str, candidate_name: str, hr_email: str, hr_name: str,
                            date: str, time: str, duration: int, video_call_link: str):
    """Send slot booking confirmation emails to both candidate and HR"""
    try:
        # Email to Candidate
        msg_candidate = MIMEMultipart("alternative")
        msg_candidate['From'] = EMAIL_USER
        msg_candidate['To'] = candidate_email
        msg_candidate['Subject'] = f"Interview Slot Confirmed - {date} at {time}"

        html_candidate = f"""
        <html>
        <body>
            <p>Dear {candidate_name},</p>
            <p>Your HR interview slot has been successfully booked!</p>
            <h3>Interview Details:</h3>
            <ul>
                <li><strong>Date:</strong> {date}</li>
                <li><strong>Time:</strong> {time}</li>
                <li><strong>Duration:</strong> {duration} minutes</li>
                <li><strong>Interviewer:</strong> {hr_name}</li>
            </ul>
            <p><strong>Video Call Link:</strong><br>
            <a href="{video_call_link}" style="display:inline-block; padding:10px 20px; background-color:#1a73e8; color:white; text-decoration:none; border-radius:5px;">Join Interview</a></p>
            <p>Direct Link: <a href="{video_call_link}">{video_call_link}</a></p>
            <hr>
            <p>Please join the meeting at the scheduled time using the link above. Make sure to:</p>
            <ul>
                <li>Test your camera and microphone before the interview</li>
                <li>Join 5 minutes early</li>
                <li>Have a stable internet connection</li>
                <li>Be in a quiet environment</li>
            </ul>
            <p>Best of luck with your interview!</p>
            <p>Best regards,<br>Speak2HR Team</p>
        </body>
        </html>
        """

        msg_candidate.attach(MIMEText(html_candidate, 'html'))

        # Email to HR
        msg_hr = MIMEMultipart("alternative")
        msg_hr['From'] = EMAIL_USER
        msg_hr['To'] = hr_email
        msg_hr['Subject'] = f"New Interview Scheduled - {candidate_name} on {date}"

        html_hr = f"""
        <html>
        <body>
            <p>Dear {hr_name},</p>
            <p>A new interview has been scheduled with you.</p>
            <h3>Interview Details:</h3>
            <ul>
                <li><strong>Candidate:</strong> {candidate_name}</li>
                <li><strong>Email:</strong> {candidate_email}</li>
                <li><strong>Date:</strong> {date}</li>
                <li><strong>Time:</strong> {time}</li>
                <li><strong>Duration:</strong> {duration} minutes</li>
            </ul>
            <p><strong>Video Call Link:</strong><br>
            <a href="{video_call_link}" style="display:inline-block; padding:10px 20px; background-color:#1a73e8; color:white; text-decoration:none; border-radius:5px;">Join Interview</a></p>
            <p>Direct Link: <a href="{video_call_link}">{video_call_link}</a></p>
            <br>
            <p>Best regards,<br>Speak2HR Team</p>
        </body>
        </html>
        """

        msg_hr.attach(MIMEText(html_hr, 'html'))

        # Send emails
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(EMAIL_USER, EMAIL_PASSWORD)

        # Send to candidate
        server.send_message(msg_candidate)
        logger.info(f"Booking confirmation email sent to candidate: {candidate_email}")

        # Send to HR
        server.send_message(msg_hr)
        logger.info(f"Booking notification email sent to HR: {hr_email}")

        server.quit()
        return True

    except Exception as e:
        logger.error(f"Failed to send booking emails: {str(e)}")
        return False

# ==================== API ENDPOINTS - AUTH ====================

@app.post("/api/auth/register")
async def register_user(request: RegisterRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT id FROM users WHERE email=?", (request.email,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="Email already registered")
        
        user_id = str(uuid.uuid4())
        status = 'pending' if request.role == 'hr' else 'active'
        registered_date = datetime.now(timezone.utc).isoformat()
        last_login = registered_date if status == 'active' else None
        
        cursor.execute('''
            INSERT INTO users (id, name, email, password, role, target_role, skills, experience_years, status, registered_date, last_login)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (user_id, request.name, request.email, request.password, request.role, request.targetRole, 
              json.dumps(request.skills) if request.skills else '[]', request.experienceYears, status, registered_date, last_login))
        
        conn.commit()
        
        if request.role == 'hr':
            raise HTTPException(status_code=400, detail="Registration successful! Your HR account is pending admin approval.")
            
        return {
            "user": {
                "id": user_id,
                "email": request.email,
                "name": request.name,
                "role": request.role,
                "targetRole": request.targetRole,
                "skills": request.skills,
                "experienceYears": request.experienceYears
            },
            "token": f"mock-jwt-token-{user_id}"
        }
    except sqlite3.Error as e:
        logger.error(f"DB Error: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")
    finally:
        conn.close()

@app.post("/api/auth/login")
async def login_user(request: LoginRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM users WHERE email=? AND password=?", (request.email, request.password))
        user = cursor.fetchone()
        
        if not user:
            raise HTTPException(status_code=401, detail="Invalid email or password")
            
        if user['role'] == 'hr':
            if user['status'] == 'pending':
                raise HTTPException(status_code=403, detail="Your HR account is pending approval.")
            if user['status'] == 'rejected':
                raise HTTPException(status_code=403, detail="Your HR account has been rejected.")
                
        # Update last login
        cursor.execute("UPDATE users SET last_login=? WHERE id=?", (datetime.now(timezone.utc).isoformat(), user['id']))
        conn.commit()
        
        return {
            "user": {
                "id": user['id'],
                "email": user['email'],
                "name": user['name'],
                "role": user['role'],
                "targetRole": user['target_role'],
                "skills": json.loads(user['skills']) if user['skills'] else [],
                "experienceYears": user['experience_years']
            },
            "token": f"mock-jwt-token-{user['id']}"
        }
    finally:
        conn.close()

@app.post("/api/auth/forgot-password")
async def forgot_password(request: ForgotPasswordRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT name FROM users WHERE email=?", (request.email,))
        user = cursor.fetchone()
        if not user:
            raise HTTPException(status_code=404, detail="Email not found")
        
        verification_code = str(random.randint(100000, 999999))
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        created_at = datetime.now(timezone.utc).isoformat()
        
        cursor.execute('''
            INSERT INTO otps (email, otp, expires_at, created_at) 
            VALUES (?, ?, ?, ?)
            ON CONFLICT(email) DO UPDATE SET 
            otp=excluded.otp, expires_at=excluded.expires_at, created_at=excluded.created_at
        ''', (request.email, verification_code, expires_at, created_at))
        conn.commit()
        
        # Send OTP via email
        try:
            msg = MIMEMultipart()
            msg['From'] = EMAIL_USER
            msg['To'] = request.email
            msg['Subject'] = "Speak2HR - Password Reset Verification Code"
            
            body = f"Hello {user['name']},\n\nYour verification code to reset your password is: {verification_code}\n\nThis code will expire in 5 minutes.\n\nSpeak2HR Team"
            msg.attach(MIMEText(body, 'plain'))
            
            server = smtplib.SMTP('smtp.gmail.com', 587)
            server.starttls()
            server.login(EMAIL_USER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_USER, request.email, msg.as_string())
            server.quit()
        except Exception as e:
            logger.error(f"Failed to send OTP via email: {e}")
            raise HTTPException(status_code=500, detail="Failed to send verification code. Check SMTP config.")
        
        return {"success": True, "message": "Verification code sent to your email"}
    finally:
        conn.close()

@app.post("/api/auth/reset-password")
async def reset_password(request: ResetPasswordRequest):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT otp, expires_at FROM otps WHERE email=?", (request.email,))
        otp_record = cursor.fetchone()
        
        if not otp_record:
            raise HTTPException(status_code=400, detail="No verification code found. Please request a new code.")
            
        expires_at = datetime.fromisoformat(otp_record['expires_at'].replace('Z', '+00:00'))
        if datetime.now(timezone.utc) > expires_at:
            cursor.execute("DELETE FROM otps WHERE email=?", (request.email,))
            conn.commit()
            raise HTTPException(status_code=400, detail="Verification code has expired.")
            
        if otp_record['otp'] != request.verificationCode:
            raise HTTPException(status_code=400, detail="Invalid verification code")
            
        # Update user password
        cursor.execute("UPDATE users SET password=? WHERE email=?", (request.newPassword, request.email))
        cursor.execute("DELETE FROM otps WHERE email=?", (request.email,))
        
        # Log the reset attempt
        cursor.execute("SELECT id FROM users WHERE email=?", (request.email,))
        user_id = cursor.fetchone()['id']
        cursor.execute("INSERT INTO activity_logs (id, user_id, action, timestamp) VALUES (?, ?, ?, ?)",
                       (str(uuid.uuid4()), user_id, "Password Reset Successful", datetime.now(timezone.utc).isoformat()))
                       
        conn.commit()
        return {"success": True, "message": "Password reset successfully"}
    finally:
        conn.close()

# ==================== API ENDPOINTS - CORRECTED ====================

@app.post("/api/resume/upload", response_model=ResumeAnalysisResponse)
async def upload_resume(file: UploadFile = File(...)):
    """Upload and analyze resume - Returns structured data"""
    temp_file_path = os.path.join(TEMP_DIR, f"temp_{uuid.uuid4()}{os.path.splitext(file.filename)[1]}")
    
    try:
        with open(temp_file_path, "wb") as temp_file:
            shutil.copyfileobj(file.file, temp_file)
        
        resume_text = process_file(temp_file_path)
        analysis_json = analyze_resume(resume_text)
        
        return {
            "summary": analysis_json,  # This contains: name, skills, experience_years, work_experience, etc.
            "skills": analysis_json.get("key_skills", [])
        }
    
    except Exception as e:
        logger.error(f"Resume upload error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if os.path.exists(temp_file_path):
            os.remove(temp_file_path)

@app.post("/api/job/match", response_model=JobMatchResponse)
async def match_job(request: JobMatchRequest):
    """Match resume with job description using Doc2Vec"""
    try:
        match_percentage = calculate_match(request.resume_summary, request.job_description)
        
        return {
            "match_percentage": match_percentage,
            "recommendation": get_match_recommendation(match_percentage),
        }
    
    except Exception as e:
        logger.error(f"Job matching error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/skill-gap/analyze", response_model=SkillGapResponse)
async def analyze_skill_gaps(request: SkillGapRequest):
    """Analyze skill gaps"""
    try:
        analysis = analyze_skill_gap(request.resume_summary, request.job_description)
        
        return SkillGapResponse(
            missing_skills=analysis.get("missing_skills", []),
            recommendations=analysis.get("recommendations", []),
            additional_training=analysis.get("additional_training", [])
        )
    
    except Exception as e:
        logger.error(f"Skill gap analysis error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/interview/generate-questions", response_model=InterviewQuestionsResponse)
async def generate_interview_questions_endpoint(request: InterviewQuestionRequest):
    """
    CORRECTED: Generate questions using structured resume data
    Frontend should send: skills array, experience years, work history
    NOT the entire resume summary text
    """
    try:
        questions, session_id = await generate_progressive_questions(
            job_description=request.job_description,
            role=request.role,
            user_id=request.user_id,
            # CORRECTED: Pass structured data
            candidate_skills=request.candidate_skills,
            candidate_experience_years=request.candidate_experience_years,
            candidate_work_history=request.candidate_work_history,
            candidate_name=request.candidate_name,
            num_questions=request.num_questions
        )
        
        questions_file = RECORDINGS_DIR / f"{session_id}_questions.json"
        with open(questions_file, 'w') as f:
            json.dump(questions, f, indent=2)
        
        return {
            "questions": questions,
            "session_id": session_id,
            "total_questions": len(questions)
        }
    
    except Exception as e:
        logger.error(f"Question generation error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
@app.post("/api/interview/evaluate-response", response_model=VideoInterviewEvaluationResult)
async def evaluate_interview_response(
    session_id: str = Form(...),
    question_id: str = Form(...),
    question: str = Form(...),
    level: int = Form(...),
    level_name: str = Form(...),
    category: str = Form(...),
    difficulty: str = Form(...),
    weight: float = Form(...),
    expected_keywords: str = Form(...),
    video_file: UploadFile = File(...),
    audio_file: UploadFile = File(...)
):
    """Evaluate video + audio interview response with DeepFace emotion analysis"""
    
    video_path = VIDEOS_DIR / f"{session_id}_{question_id}_video.mp4"
    audio_path = RECORDINGS_DIR / f"{session_id}_{question_id}_audio.wav"
    
    try:
        # Parse expected keywords
        expected_keywords_list = json.loads(expected_keywords)
        
        # Save video
        video_contents = await video_file.read()
        with open(video_path, "wb") as f:
            f.write(video_contents)
        
        # Save audio
        audio_contents = await audio_file.read()
        with open(audio_path, "wb") as f:
            f.write(audio_contents)
        
        # Get video duration
        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        video_duration = frame_count / fps if fps > 0 else 0
        cap.release()
        
        # Parallel processing
        emotion_task = asyncio.create_task(asyncio.to_thread(analyze_emotions_in_video, str(video_path)))
        
        # Transcribe audio using Gemini
        client = get_client("emotion")
        with open(audio_path, 'rb') as f:
            audio_data = base64.b64encode(f.read()).decode('utf-8')
        
        transcription_response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[
                {"text": "Transcribe this audio to text. Return ONLY the transcription, no additional text."},
                {"inline_data": {"mime_type": "audio/wav", "data": audio_data}}
            ]
        )
        transcription = transcription_response.text.strip()
        
        # Wait for emotion analysis
        emotion_analysis = await emotion_task
        
        # Evaluate audio response
        audio_evaluation = await evaluate_audio_response(
            question, 
            transcription, 
            difficulty, 
            category, 
            expected_keywords_list
        )
        
        # Calculate scores
        relevance_score = audio_evaluation.get('relevance', 0.5)
        clarity_score = audio_evaluation.get('clarity', 0.5)
        confidence_score = audio_evaluation.get('confidence', 0.5)
        technical_score = audio_evaluation.get('technical_accuracy', 0.5)
        keyword_score = calculate_keyword_usage(transcription, expected_keywords_list)
        emotion_score = map_emotion_to_score(emotion_analysis)
        
        # Weighted average
        base_score = (
            relevance_score * 0.25 +
            clarity_score * 0.20 +
            confidence_score * 0.15 +
            technical_score * 0.20 +
            keyword_score * 0.10 +
            emotion_score * 0.10
        )
        
        weighted_score = base_score * weight
        
        # Create result
        result = {
            'question_id': question_id,
            'question': question,
            'level': level,
            'level_name': level_name,
            'category': category,
            'difficulty': difficulty,
            'weight': weight,
            'transcription': transcription,
            'audio_evaluation': audio_evaluation,
            'emotion_analysis': emotion_analysis,
            'relevance_score': relevance_score,
            'clarity_score': clarity_score,
            'confidence_score': confidence_score,
            'technical_accuracy_score': technical_score,
            'keyword_usage_score': keyword_score,
            'emotion_score': emotion_score,
            'weighted_score': weighted_score,
            'session_id': session_id,
            'timestamp': datetime.now().isoformat(),
            'video_duration': video_duration,
            'audio_duration': video_duration
        }
        
        # Store evaluation
        if session_id not in INTERVIEW_EVALUATIONS:
            INTERVIEW_EVALUATIONS[session_id] = []
        
        INTERVIEW_EVALUATIONS[session_id].append(result)
        
        # Save to file
        eval_file = RECORDINGS_DIR / f"{session_id}_evaluations.json"
        with open(eval_file, 'w') as f:
            json.dump(INTERVIEW_EVALUATIONS[session_id], f, indent=2)
        
        return VideoInterviewEvaluationResult(**result)
    
    except Exception as e:
        logger.error(f"Evaluation error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/interview/session/{session_id}")
async def get_session_summary(session_id: str):
    """Get session summary and statistics"""
    evaluations = INTERVIEW_EVALUATIONS.get(session_id, [])
    
    if not evaluations:
        eval_file = RECORDINGS_DIR / f"{session_id}_evaluations.json"
        if eval_file.exists():
            with open(eval_file, 'r') as f:
                evaluations = json.load(f)
                INTERVIEW_EVALUATIONS[session_id] = evaluations
        else:
            raise HTTPException(status_code=404, detail="Session not found")
    
    # Calculate statistics
    total_questions = len(evaluations)
    avg_score = sum(e['weighted_score'] / e['weight'] for e in evaluations) / total_questions
    weighted_avg = sum(e['weighted_score'] for e in evaluations) / total_questions
    
    # Category scores
    category_scores = {}
    for e in evaluations:
        cat = e['category']
        if cat not in category_scores:
            category_scores[cat] = []
        category_scores[cat].append(e['weighted_score'] / e['weight'])
    
    category_avg = {
        cat: sum(scores) / len(scores) 
        for cat, scores in category_scores.items()
    }
    
    # Difficulty scores
    difficulty_scores = {}
    for e in evaluations:
        diff = e['difficulty']
        if diff not in difficulty_scores:
            difficulty_scores[diff] = []
        difficulty_scores[diff].append(e['weighted_score'] / e['weight'])
    
    difficulty_avg = {
        diff: sum(scores) / len(scores) 
        for diff, scores in difficulty_scores.items()
    }
    
    # Overall emotion
    emotions = [e['emotion_analysis']['dominant_emotion'] for e in evaluations]
    emotion_counts = {}
    for emotion in emotions:
        emotion_counts[emotion] = emotion_counts.get(emotion, 0) + 1
    overall_emotion = max(emotion_counts, key=emotion_counts.get)
    
    # Stress level
    high_stress = sum(1 for e in evaluations if len(e['emotion_analysis']['stress_indicators']) > 0)
    stress_ratio = high_stress / total_questions
    
    if stress_ratio > 0.6:
        stress_level = "High"
    elif stress_ratio > 0.3:
        stress_level = "Medium"
    else:
        stress_level = "Low"
    
    # Recommendation
    if weighted_avg >= 0.85:
        recommendation = "Excellent performance! You're ready for real interviews."
    elif weighted_avg >= 0.75:
        recommendation = "Good performance. Work on the areas mentioned in detailed feedback."
    elif weighted_avg >= 0.60:
        recommendation = "Average performance. More practice needed in several areas."
    else:
        recommendation = "Needs significant improvement. Consider focused practice and coaching."
    
    return {
        "session_id": session_id,
        "user_id": evaluations[0].get('session_id', 'unknown'),
        "total_questions": total_questions,
        "questions_answered": total_questions,
        "average_score": avg_score,
        "weighted_average_score": weighted_avg,
        "category_scores": category_avg,
        "difficulty_scores": difficulty_avg,
        "overall_emotion": overall_emotion,
        "stress_level": stress_level,
        "recommendation": recommendation,
        "evaluations": evaluations
    }

@app.post("/api/interview/generate-report")
async def generate_report_endpoint(request: ReportRequest):
    """Generate and optionally email comprehensive PDF report"""
    try:
        pdf_filename = generate_comprehensive_report(
            request.session_id,
            request.user_name,
            request.user_email,
            request.role
        )
        
        pdf_path = REPORTS_DIR / pdf_filename
        
        # Send email if requested
        email_sent = False
        if request.send_email:
            email_sent = send_email_with_report(
                request.user_email,
                request.user_name,
                pdf_path
            )
        
        return {
            "success": True,
            "report_filename": pdf_filename,
            "download_url": f"/api/interview/download-report/{pdf_filename}",
            "email_sent": email_sent
        }
    
    except Exception as e:
        logger.error(f"Report generation error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/interview/download-report/{filename}")
async def download_report(filename: str):
    """Download PDF report"""
    pdf_path = REPORTS_DIR / filename
    
    if not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Report not found")
    
    return FileResponse(
        path=str(pdf_path),
        filename=filename,
        media_type='application/pdf'
    )

@app.post("/api/assessment/generate", response_model=DailyAssessmentResponse)
async def generate_daily_assessment(request: DailyAssessmentRequest):
    """Generate daily assessment with unique questions"""
    try:
        questions, assessment_id = await generate_daily_questions(
            request.user_id,
            request.role,
            request.difficulty,
            request.category,
            request.num_questions
        )
        
        # Store assessment
        assessment_data = {
            'assessment_id': assessment_id,
            'user_id': request.user_id,
            'role': request.role,
            'difficulty': request.difficulty,
            'category': request.category,
            'questions': questions,
            'date': datetime.now().isoformat()
        }
        
        assessment_file = ASSESSMENTS_DIR / f"{assessment_id}.json"
        with open(assessment_file, 'w') as f:
            json.dump(assessment_data, f, indent=2)
        
        return {
            'assessment_id': assessment_id,
            'questions': questions,
            'total_questions': len(questions),
            'date': datetime.now().strftime("%Y-%m-%d")
        }
    
    except Exception as e:
        logger.error(f"Assessment generation error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/assessment/submit", response_model=AssessmentResult)
async def submit_assessment(submission: AssessmentSubmission):
    """Submit and evaluate daily assessment"""
    try:
        result = await evaluate_daily_assessment(
            submission.assessment_id,
            submission.user_id,
            submission.answers
        )
        
        # Store result
        result_file = ASSESSMENTS_DIR / f"{submission.assessment_id}_result.json"
        with open(result_file, 'w') as f:
            json.dump(result, f, indent=2)
        
        return AssessmentResult(**result)
    
    except Exception as e:
        logger.error(f"Assessment submission error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/assessment/history/{user_id}")
async def get_assessment_history(user_id: str, limit: int = 10):
    """Get user's assessment history"""
    try:
        history = []
        
        for result_file in ASSESSMENTS_DIR.glob(f"*_result.json"):
            with open(result_file, 'r') as f:
                result_data = json.load(f)
            
            if result_data.get('user_id') == user_id:
                history.append({
                    'assessment_id': result_data['assessment_id'],
                    'date': result_data['date'],
                    'score_percentage': result_data['score_percentage'],
                    'total_questions': result_data['total_questions'],
                    'correct_answers': result_data['correct_answers']
                })
        
        # Sort by date
        history.sort(key=lambda x: x['date'], reverse=True)
        
        return {
            'user_id': user_id,
            'total_assessments': len(history),
            'assessments': history[:limit]
        }
    
    except Exception as e:
        logger.error(f"History retrieval error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/candidates/activities/{user_id}")
async def get_candidate_activities(user_id: str):
    """Get aggregated activities for candidate dashboard"""
    try:
        activities = []
        
        # 1. Fetch assessments
        for result_file in ASSESSMENTS_DIR.glob("*_result.json"):
            try:
                with open(result_file, 'r') as f:
                    result_data = json.load(f)
                
                if result_data.get('user_id') == user_id:
                    activities.append({
                        "id": result_data['assessment_id'],
                        "type": "assessment",
                        "title": "Daily Assessment",
                        "score": result_data.get('score_percentage', 0),
                        "date": result_data.get('date', datetime.now(timezone.utc).isoformat()),
                        "status": "completed"
                    })
            except Exception:
                pass
                
        # 2. Fetch completed video interviews from DB
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM video_sessions WHERE candidate_id = ?", (user_id,))
            sessions = cursor.fetchall()
            conn.close()
            
            for s in sessions:
                # Basic score placeholder, actual score would come from evaluations table
                activities.append({
                    "id": s["id"],
                    "type": "interview",
                    "title": "AI Interview Session",
                    "score": 0, # Placeholder, connect to evaluations in the future
                    "date": s["created_at"] or datetime.now(timezone.utc).isoformat(),
                    "status": s["status"]
                })
        except Exception as db_e:
            logger.error(f"DB error fetching activities: {db_e}")

        # Sort by date descending
        activities.sort(key=lambda x: x["date"], reverse=True)
        return {"activities": activities[:10]} # return top 10

    except Exception as e:
        logger.error(f"Activities retrieval error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/candidates/dashboard/{user_id}")
async def get_candidate_dashboard(user_id: str):
    """Get aggregated stats and progress for candidate dashboard"""
    try:
        # Load all assessments for user
        user_assessments = []
        for result_file in ASSESSMENTS_DIR.glob("*_result.json"):
            try:
                with open(result_file, 'r') as f:
                    data = json.load(f)
                if data.get('user_id') == user_id:
                    user_assessments.append(data)
            except Exception:
                pass
                
        # Load all interviews from video_sessions
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM video_sessions WHERE candidate_id = ?", (user_id,))
        video_sessions = cursor.fetchall()
        
        # Load evaluations to get interview scores
        cursor.execute("SELECT score FROM evaluations WHERE candidate_id = ?", (user_id,))
        evaluations = cursor.fetchall()
        conn.close()

        # Stats calculation
        completed_interviews = len(evaluations)
        total_sessions = len(video_sessions)
        pending_assessments = 1 if len(user_assessments) == 0 else 0  # mock logic
        
        # Average score from assessments + interviews
        total_scores = [a.get('score_percentage', 0) for a in user_assessments] + [e['score'] for e in evaluations]
        average_score = sum(total_scores) / len(total_scores) if total_scores else 0
        
        # Progress calculation
        overall_progress = average_score
        
        # Aggregate category breakdown from assessments if available
        technical_score = 0
        communication_score = 0
        technical_count = 0
        comm_count = 0
        
        for a in user_assessments:
            categories = a.get('category_breakdown', {})
            # Mocking category extraction if not explicitly "Technical"
            if isinstance(categories, dict):
                for k, v in categories.items():
                    if 'tech' in k.lower() or 'coding' in k.lower():
                        technical_score += v
                        technical_count += 1
                    elif 'comm' in k.lower() or 'soft' in k.lower():
                        communication_score += v
                        comm_count += 1
                        
        tech_progress = technical_score / technical_count if technical_count else (overall_progress if overall_progress else 80)
        comm_progress = communication_score / comm_count if comm_count else (overall_progress if overall_progress else 75)
        
        # Performance trend (mocked based on actual scores if avaiable)
        perf_data = [65, 70, 75, int(overall_progress) if overall_progress else 80]
        
        return {
            "stats": {
                "completedInterviews": completed_interviews,
                "pendingAssessments": pending_assessments,
                "averageScore": int(average_score),
                "totalSessions": total_sessions
            },
            "progress": {
                "overall": int(overall_progress),
                "technical": int(tech_progress),
                "communication": int(comm_progress)
            },
            "performanceData": {
                "labels": ['Week 1', 'Week 2', 'Week 3', 'Week 4'],
                "datasets": [{
                    "label": 'Performance Score',
                    "data": perf_data,
                    "borderColor": '#1976d2',
                    "backgroundColor": 'rgba(25, 118, 210, 0.1)',
                    "fill": True,
                    "tension": 0.4
                }]
            },
            "skillsData": {
                "labels": ['Technical', 'Communication', 'Problem Solving', 'Behavioral'],
                "datasets": [{
                    "data": [int(tech_progress), int(comm_progress), 80, 85],
                    "backgroundColor": ['#1976d2', '#42a5f5', '#90caf9', '#bbdefb']
                }]
            }
        }
    except Exception as e:
        logger.error(f"Dashboard data retrieval error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ==================== SLOTS ENDPOINTS ====================
# REDUNDANT ENDPOINTS REMOVED - CONSOLIDATED BELOW

@app.post("/api/slots")
async def create_slot(request: dict):
    """Create a new slot"""
    try:
        slot_id = request.get("id", f"slot-{uuid.uuid4()}")
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO video_sessions (id, hr_name, hr_email, date, time, duration, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            slot_id,
            request.get("hrName", "HR Manager"),
            request.get("hrEmail", "hr@speak2hr.com"),
            request.get("date"),
            request.get("time"),
            request.get("duration", 30),
            request.get("status", "available"),
            datetime.now(timezone.utc).isoformat()
        ))
        conn.commit()
        conn.close()
        return {"id": slot_id, "success": True}
    except Exception as e:
        logger.error(f"Error creating slot: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/slots/{slot_id}")
async def update_slot(slot_id: str, request: dict):
    """Update a slot"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE video_sessions 
            SET date=?, time=?, duration=?, status=?, hr_name=?, hr_email=?
            WHERE id=?
        ''', (
            request.get("date"),
            request.get("time"),
            request.get("duration", 30),
            request.get("status", "available"),
            request.get("hrName"),
            request.get("hrEmail"),
            slot_id
        ))
        conn.commit()
        conn.close()
        return {"success": True, "id": slot_id}
    except Exception as e:
        logger.error(f"Error updating slot: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/slots/{slot_id}")
async def delete_slot(slot_id: str):
    """Delete a slot"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM video_sessions WHERE id=?", (slot_id,))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        logger.error(f"Error deleting slot: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# DUPLICATE BOOKING ENDPOINT REMOVED - CONSOLIDATED BELOW

@app.post("/api/slots/cancel/{slot_id}")
async def cancel_slot(slot_id: str, request: dict):
    """Cancel a booked slot"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE video_sessions 
            SET status='available', candidate_id=NULL, candidate_name=NULL, candidate_email=NULL, video_link=NULL
            WHERE id=?
        ''', (slot_id,))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        logger.error(f"Error canceling slot: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/evaluations")
async def get_all_evaluations():
    """Get all evaluations"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM evaluations")
        evaluations = cursor.fetchall()
        conn.close()
        return [dict(e) for e in evaluations]
    except Exception as e:
        logger.error(f"Error fetching evaluations: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/evaluations")
async def create_evaluation(request: dict):
    """Create a new evaluation"""
    try:
        eval_id = request.get("id", f"eval-{int(time.time()*1000)}")
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO evaluations (id, candidate_id, hr_id, score, feedback, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            eval_id,
            request.get("candidateId"),
            request.get("hrId"),
            request.get("score", 0),
            json.dumps(request.get("feedback", {})),
            request.get("status", "pending"),
            datetime.now(timezone.utc).isoformat()
        ))
        conn.commit()
        conn.close()
        return {"id": eval_id}
    except Exception as e:
        logger.error(f"Error creating evaluation: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/evaluations/{eval_id}/submit")
async def submit_evaluation(eval_id: str, request: dict):
    """Submit evaluation and update candidate status"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Determine score from request (if complex scoring, just grab average)
        score = request.get("score")
        if score is None:
             # Calculate from skills if present
             scores = request.get("scores", {})
             if scores:
                 score = sum([int(v) for v in scores.values()]) / len(scores)
             else:
                 score = 0
                 
        decision = request.get("decision", "pending")
        
        cursor.execute('''
            UPDATE evaluations 
            SET score=?, feedback=?, status='completed'
            WHERE id=?
        ''', (
            score,
            json.dumps(request),
            eval_id
        ))
        
        # Get candidate id for this evaluation
        cursor.execute("SELECT candidate_id FROM evaluations WHERE id=?", (eval_id,))
        eval_row = cursor.fetchone()
        
        if eval_row and eval_row["candidate_id"]:
            # Update user status
            cursor.execute("UPDATE users SET status=? WHERE id=?", (decision, eval_row["candidate_id"]))
            
        conn.commit()
        conn.close()
        return {"success": True, "id": eval_id}
    except Exception as e:
        logger.error(f"Error submitting evaluation: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

# ==================== ADMIN ENDPOINTS ====================

@app.get("/api/hr/stats")
async def get_hr_stats():
    """Get aggregated stats for HR dashboard"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Total Candidates
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE role = 'candidate'")
        total_candidates = cursor.fetchone()['count']
        
        # Interviews Today
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        cursor.execute("SELECT COUNT(*) as count FROM video_sessions WHERE date = ? AND status = 'booked'", (today,))
        interviews_today = cursor.fetchone()['count']
        
        # Pending Evaluations
        cursor.execute("SELECT COUNT(*) as count FROM evaluations WHERE status = 'pending'")
        pending_evaluations = cursor.fetchone()['count']
        
        # Average Score
        cursor.execute("SELECT AVG(score) as avg_score FROM evaluations WHERE score > 0")
        avg_score_row = cursor.fetchone()
        average_score = avg_score_row['avg_score'] if avg_score_row and avg_score_row['avg_score'] else 0
        
        conn.close()

        return {
            "totalCandidates": total_candidates,
            "interviewsToday": interviews_today,
            "pendingEvaluations": pending_evaluations,
            "averageScore": round(average_score, 1)
        }
    except Exception as e:
        logger.error(f"Error fetching HR stats: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/admin/users")
async def get_all_users():
    """Get all system users (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, email, role, target_role, skills, experience_years, status, registered_date, last_login FROM users")
        users = cursor.fetchall()
        conn.close()
        return [dict(u) for u in users]
    except Exception as e:
        logger.error(f"Error fetching users: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/admin/users/{user_id}")
async def update_user(user_id: str, user_data: dict):
    """Update user information (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        update_fields = []
        params = []
        mapping = {
            "name": "name", "email": "email", "role": "role", 
            "status": "status", "targetRole": "target_role"
        }
        
        for k, v in user_data.items():
            if k in mapping:
                update_fields.append(f"{mapping[k]}=?")
                params.append(v)
                
        if not update_fields:
             return {"success": True}
             
        params.append(user_id)
        query = f"UPDATE users SET {', '.join(update_fields)} WHERE id=?"
        
        cursor.execute(query, tuple(params))
        conn.commit()
        conn.close()
        
        return {"success": True, "id": user_id}
    except Exception as e:
        logger.error(f"Error updating user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/admin/users/{user_id}")
async def delete_user(user_id: str):
    """Delete a user (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
        conn.close()
        return {"success": True}
    except Exception as e:
        logger.error(f"Error deleting user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/admin/hr-pending")
async def get_pending_hr_requests():
    """Get pending HR approval requests (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, email, status, registered_date FROM users WHERE role = 'hr' AND status = 'pending'")
        users = cursor.fetchall()
        conn.close()
        return [dict(u) for u in users]
    except Exception as e:
        logger.error(f"Error fetching pending HR requests: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/admin/hr-approve/{user_id}")
async def approve_hr_user(user_id: str):
    """Approve an HR user (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET status = 'approved' WHERE id = ?", (user_id,))
        conn.commit()
        conn.close()
        return {"success": True, "id": user_id}
    except Exception as e:
        logger.error(f"Error approving HR user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/admin/hr-reject/{user_id}")
async def reject_hr_user(user_id: str):
    """Reject an HR user (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET status = 'rejected' WHERE id = ?", (user_id,))
        conn.commit()
        conn.close()
        return {"success": True, "id": user_id}
    except Exception as e:
        logger.error(f"Error rejecting HR user: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/admin/stats")
async def get_system_stats():
    """Get system statistics (admin only)"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) as c FROM users")
        total_users = cursor.fetchone()["c"]
        
        cursor.execute("SELECT COUNT(*) as c FROM users WHERE status IN ('active', 'approved')")
        active_users = cursor.fetchone()["c"]
        
        cursor.execute("SELECT COUNT(*) as c FROM users WHERE role = 'candidate'")
        total_candidates = cursor.fetchone()["c"]
        
        cursor.execute("SELECT COUNT(*) as c FROM users WHERE role = 'hr'")
        total_hr = cursor.fetchone()["c"]
        
        cursor.execute("SELECT COUNT(*) as c FROM users WHERE role = 'hr' AND status = 'pending'")
        pending_hr = cursor.fetchone()["c"]
        
        cursor.execute("SELECT COUNT(*) as c FROM evaluations")
        total_interviews = cursor.fetchone()["c"]
        
        cursor.execute("SELECT COUNT(*) as c FROM evaluations WHERE status = 'pending'")
        pending_evaluations = cursor.fetchone()["c"]
        
        conn.close()

        # Count files in various directories for extra basic stats
        total_reports = len(list(REPORTS_DIR.glob("*.pdf")))
        total_assessments = len(list(ASSESSMENTS_DIR.glob("*_result.json")))
        total_videos = len(list(VIDEOS_DIR.glob("*.webm"))) + len(list(VIDEOS_DIR.glob("*.mp4")))

        return {
            "totalUsers": total_users,
            "activeUsers": active_users,
            "totalCandidates": total_candidates,
            "totalHRUsers": total_hr,
            "totalInterviews": total_interviews,
            "pendingHRApprovals": pending_hr,
            "pendingEvaluations": pending_evaluations,
            "totalAssessments": total_assessments,
            "totalVideos": total_videos
        }
    except Exception as e:
        logger.error(f"Error fetching system stats: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hr/stats")
async def get_hr_stats():
    """Get stats for HR dashboard"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE role='candidate'")
        total_candidates = cursor.fetchone()['count']
        
        cursor.execute("SELECT COUNT(*) as count FROM assessments")
        active_assessments = cursor.fetchone()['count']
        
        cursor.execute("SELECT COUNT(*) as count FROM video_sessions WHERE status='booked'")
        planned_interviews = cursor.fetchone()['count']
        
        # New applications this month (simplified)
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE role='candidate' AND registered_date >= ?", 
                       ((datetime.now() - timedelta(days=30)).isoformat(),))
        new_applications = cursor.fetchone()['count']
        
        conn.close()
        
        return {
            "totalCandidates": total_candidates,
            "activeAssessments": active_assessments,
            "plannedInterviews": planned_interviews,
            "newApplications": new_applications,
            "interviewPassRate": 75, # Placeholder
            "averageScore": 82 # Placeholder
        }
    except Exception as e:
        logger.error(f"Error fetching HR stats: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/candidates")
async def get_all_candidates():
    """Get all candidates for HR dashboard"""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT id, name, email, target_role, status FROM users WHERE role='candidate'")
        users = cursor.fetchall()
        
        candidates = []
        for user in users:
            # Get average score from assessments
            cursor.execute("SELECT score_percentage FROM assessments WHERE user_id = ?", (user['id'],))
            scores = cursor.fetchall()
            avg_score = sum(s['score_percentage'] for s in scores) / len(scores) if scores else 0
            
            candidates.append({
                "id": user['id'],
                "name": user['name'],
                "email": user['email'],
                "role": user['target_role'] or "Candidate",
                "score": round(avg_score, 1),
                "status": "Passed" if avg_score >= 70 else ("Failed" if scores else "New")
            })
            
        conn.close()
        return candidates
    except Exception as e:
        logger.error(f"Error fetching candidates: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/admin/settings")
async def get_system_settings():
    """Get system settings (admin only)"""
    try:
        # In a real implementation, fetch from database or config
        return {
            "siteName": "Speak2HR",
            "allowRegistration": True,
            "hrAutoApproval": False,
            "emailNotifications": True,
            "maintenanceMode": False,
            "maxInterviewDuration": 60,
            "assessmentPassScore": 70
        }
    except Exception as e:
        logger.error(f"Error fetching settings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/admin/settings")
async def update_system_settings(settings: dict):
    """Update system settings (admin only)"""
    try:
        # In a real implementation, save to database or config file
        return {
            "success": True,
            "message": "Settings would be updated",
            "settings": settings
        }
    except Exception as e:
        logger.error(f"Error updating settings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/slots/book")
async def book_slot(request: SlotBookingRequest):
    """Book an interview slot and send confirmation emails with video call link"""
    try:
        room_name = f"room_{request.slot_id}"
        video_call_link = f"/video-call/{room_name}"

        # Try to save to DB first to ensure consistent state
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Check if slot exists
            cursor.execute("SELECT * FROM video_sessions WHERE id = ?", (request.slot_id,))
            existing_slot = cursor.fetchone()
            
            if existing_slot:
                cursor.execute('''
                    UPDATE video_sessions 
                    SET candidate_id=?, candidate_name=?, candidate_email=?, 
                        hr_name=?, hr_email=?, status='booked', video_link=?
                    WHERE id=?
                ''', (
                    request.candidate_id, request.candidate_name, request.candidate_email,
                    request.hr_name, request.hr_email, video_call_link, request.slot_id
                ))
            else:
                cursor.execute('''
                    INSERT INTO video_sessions (
                        id, hr_name, hr_email, candidate_id, candidate_name, candidate_email,
                        date, time, duration, status, video_link, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    request.slot_id, request.hr_name, request.hr_email,
                    request.candidate_id, request.candidate_name, request.candidate_email,
                    request.date, request.time, request.duration, "booked",
                    video_call_link, datetime.now(timezone.utc).isoformat()
                ))
            conn.commit()
            conn.close()
        except Exception as db_e:
            logger.error(f"Error saving video session to DB: {db_e}")
            raise HTTPException(status_code=500, detail="Database error during booking")

        # Now send emails
        email_sent = send_slot_booking_email(
            candidate_email=request.candidate_email,
            candidate_name=request.candidate_name,
            hr_email=request.hr_email,
            hr_name=request.hr_name,
            date=request.date,
            time=request.time,
            duration=request.duration,
            video_call_link=video_call_link
        )

        return {
            "success": True,
            "message": "Slot booked successfully",
            "video_call_link": video_call_link,
            "email_sent": email_sent,
            "slot_id": request.slot_id
        }

    except Exception as e:
        logger.error(f"Slot booking error: {str(e)}")
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(status_code=500, detail=str(e))

class SlotCreateRequest(BaseModel):
    id: str
    date: str
    time: str
    duration: int
    hrName: str
    hrEmail: Optional[str] = None
    status: str = "available"

@app.get("/api/slots")
async def get_all_slots():
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM video_sessions")
        slots = cursor.fetchall()
        conn.close()
        
        result = []
        for s in slots:
            result.append({
                "id": s["id"],
                "date": s["date"],
                "time": s["time"],
                "duration": s["duration"],
                "status": s["status"],
                "candidateId": s["candidate_id"],
                "candidate": s["candidate_name"],
                "candidateEmail": s["candidate_email"],
                "hrName": s["hr_name"],
                "hrEmail": s["hr_email"],
                "videoCallLink": s["video_link"] # Ensure frontend receives this key
            })
        return result
    except Exception as e:
        logger.error(f"Error fetching slots: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "message": "Speak2HR AI Interview System",
        "version": "3.1.0",
        "features": [
            "Resume analysis with structured extraction",
            "Personalized questions (Skills + Experience + JD based)",
            "8-level progressive difficulty",
            "Video + Audio recording per question",
            "DeepFace emotion analysis",
            "Multi-API parallel processing (5 keys)",
            "Daily unique assessments",
            "Comprehensive PDF reports",
            "Email delivery",
            "Admin panel with user management"
        ],
        "active_api_keys": sum(1 for key in API_KEYS.values() if key),
        "model": GEMINI_MODEL
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
