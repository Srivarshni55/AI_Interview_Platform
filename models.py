from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from database import db

# Define model structures for the AI Interview Platform.

class User(db.Model):
    """
    User model representing registered users (e.g., Admin, HR, Candidate).
    """
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='Candidate')  # Admin, HR, Candidate
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Candidate Profile Fields
    phone_number = db.Column(db.String(20), nullable=True)
    skills = db.Column(db.Text, nullable=True)
    education = db.Column(db.Text, nullable=True)
    experience = db.Column(db.Text, nullable=True)

    # One-to-one relationship with Resume
    resume = db.relationship('Resume', backref='user', uselist=False, cascade="all, delete-orphan")

    def set_password(self, password):
        """Hashes the password and stores it."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verifies the hashed password."""
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.email} ({self.role})>'


class Resume(db.Model):
    """
    Resume model representing a candidate's uploaded resume.
    """
    __tablename__ = 'resumes'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    filename = db.Column(db.String(256), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Resume Analysis Fields
    resume_score = db.Column(db.Integer, default=0)
    skills_detected = db.Column(db.Text, nullable=True)  # Comma-separated
    missing_skills = db.Column(db.Text, nullable=True)   # Comma-separated
    strengths = db.Column(db.Text, nullable=True)        # JSON or newline-separated
    weaknesses = db.Column(db.Text, nullable=True)       # JSON or newline-separated
    suggestions = db.Column(db.Text, nullable=True)      # JSON or newline-separated
    job_roles = db.Column(db.Text, nullable=True)        # Comma-separated
    extracted_text = db.Column(db.Text, nullable=True)   # Raw extracted text
    analyzed_at = db.Column(db.DateTime, nullable=True)

    def __repr__(self):
        return f'<Resume {self.filename} (Uploaded: {self.uploaded_at}, Score: {self.resume_score})>'


class Interview(db.Model):
    """
    Interview model representing a scheduled interview session.
    """
    __tablename__ = 'interviews'

    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    hr_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    interview_date = db.Column(db.String(10), nullable=False)  # YYYY-MM-DD
    interview_time = db.Column(db.String(5), nullable=False)   # HH:MM
    interview_type = db.Column(db.String(50), nullable=False)  # Technical, HR, Aptitude
    duration = db.Column(db.Integer, nullable=False)           # in minutes
    meeting_link = db.Column(db.String(256), nullable=False)
    status = db.Column(db.String(20), default='Scheduled')     # Scheduled, Completed, Cancelled
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Interview Evaluation Scores
    score_technical = db.Column(db.Integer, default=0)
    score_communication = db.Column(db.Integer, default=0)
    score_problem_solving = db.Column(db.Integer, default=0)
    score_overall = db.Column(db.Integer, default=0)
    recommendation = db.Column(db.String(20), default='Pending')  # Selected, On Hold, Rejected, Pending
    hr_remarks = db.Column(db.Text, nullable=True)

    # Relationships to access candidate and HR details
    candidate = db.relationship('User', foreign_keys=[candidate_id], backref='candidate_interviews')
    hr = db.relationship('User', foreign_keys=[hr_id], backref='hr_interviews')

    def __repr__(self):
        return f'<Interview Candidate ID: {self.candidate_id} - Score: {self.score_overall} (Recommendation: {self.recommendation})>'


class InterviewAnswer(db.Model):
    """
    InterviewAnswer model representing responses from candidates for specific questions.
    """
    __tablename__ = 'interview_answers'

    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(db.Integer, db.ForeignKey('interviews.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    answer_text = db.Column(db.Text, nullable=False)
    submitted_at = db.Column(db.DateTime, default=datetime.utcnow)

    interview = db.relationship('Interview', backref=db.backref('answers', lazy=True, cascade="all, delete-orphan"))

    def __repr__(self):
        return f'<InterviewAnswer Question: {self.question_text[:20]} - Answer: {self.answer_text[:20]}>'
