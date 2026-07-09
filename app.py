import os
import re
import json
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory, jsonify
from werkzeug.utils import secure_filename
from pypdf import PdfReader
from flask_mail import Mail, Message
from config import Config
from database import db
from models import User, Resume, Interview, InterviewAnswer

app = Flask(__name__)

# Configuration
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev_secret_key_change_in_production')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///interview_platform.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
app.config['UPLOAD_RESUMES_FOLDER'] = os.path.join(app.config['UPLOAD_FOLDER'], 'resumes')

# Load separate SMTP configuration settings
app.config.from_object(Config)
mail = Mail(app)

# Initialize Database
db.init_app(app)

# Ensure upload folders exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['UPLOAD_RESUMES_FOLDER'], exist_ok=True)

# Helper function to check if email is valid
def is_valid_email(email):
    email_regex = r'^[\w\.-]+@[\w\.-]+\.\w+$'
    return re.match(email_regex, email) is not None

# Helper to fetch active session user
def get_logged_in_user():
    if 'user_id' in session:
        return db.session.get(User, session['user_id'])
    return None

# Base Routes
@app.route('/')
def index():
    user = get_logged_in_user()
    return render_template('index.html', user=user)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect_to_dashboard(session.get('role'))

    if request.method == 'POST':
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        role = request.form.get('role')

        # Form validations
        if not full_name or not email or not password or not confirm_password or not role:
            flash('All fields are required.', 'danger')
            return render_template('register.html')

        if not is_valid_email(email):
            flash('Please enter a valid email address.', 'danger')
            return render_template('register.html')

        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'danger')
            return render_template('register.html')

        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return render_template('register.html')

        if role not in ['Candidate', 'HR', 'Admin']:
            flash('Invalid role selected.', 'danger')
            return render_template('register.html')

        # Unique email constraint check
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash('An account with this email already exists.', 'danger')
            return render_template('register.html')

        # Save new user to SQLite database
        new_user = User(full_name=full_name, email=email, role=role)
        new_user.set_password(password)

        try:
            db.session.add(new_user)
            db.session.commit()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            db.session.rollback()
            flash('An error occurred during registration. Please try again.', 'danger')
            return render_template('register.html')

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect_to_dashboard(session.get('role'))

    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')

        if not email or not password:
            flash('Email and password are required.', 'danger')
            return render_template('login.html')

        user = User.query.filter_by(email=email).first()

        # Credentials and password validation
        if user and user.check_password(password):
            session['user_id'] = user.id
            session['role'] = user.role
            session['full_name'] = user.full_name
            flash(f'Welcome back, {user.full_name}!', 'success')
            return redirect_to_dashboard(user.role)
        else:
            flash('Invalid email or password.', 'danger')
            return render_template('login.html')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('login'))

# Role-Based Dashboard Routes
@app.route('/dashboard/admin')
def admin_dashboard():
    user = get_logged_in_user()
    if not user:
        flash('Please log in to access the admin dashboard.', 'warning')
        return redirect(url_for('login'))
    if user.role != 'Admin':
        flash('Unauthorized access. Redirected to your respective dashboard.', 'danger')
        return redirect_to_dashboard(user.role)
    
    # 1. Total Registered Candidates
    candidates_count = User.query.filter_by(role='Candidate').count()
    
    # 2. Total Resume Uploads
    resumes_count = Resume.query.count()
    
    # 3. Total Completed Interviews
    completed_count = Interview.query.filter_by(status='Completed').count()
    
    # 4. Total Pending/Scheduled Interviews
    pending_count = Interview.query.filter_by(status='Scheduled').count()
    
    # 5. Total Interview Answers Submitted
    answers_count = InterviewAnswer.query.count()

    stats = {
        'candidates_count': candidates_count,
        'resumes_count': resumes_count,
        'completed_count': completed_count,
        'pending_count': pending_count,
        'answers_count': answers_count
    }

    # Populate dynamic activities list from database logs
    activities = []
    # Candidate accounts registered
    new_users = User.query.filter_by(role='Candidate').order_by(User.created_at.desc()).limit(5).all()
    for u in new_users:
        activities.append({
            'timestamp': u.created_at,
            'role': u.role,
            'event': f"Registered candidate account: {u.full_name}",
            'status': 'Success'
        })
    # Resumes uploaded
    new_resumes = Resume.query.order_by(Resume.uploaded_at.desc()).limit(5).all()
    for r in new_resumes:
        cand_user = db.session.get(User, r.user_id)
        cand_name = cand_user.full_name if cand_user else f"User ID {r.user_id}"
        activities.append({
            'timestamp': r.uploaded_at,
            'role': 'Candidate',
            'event': f"Uploaded resume: {cand_name} ({r.filename})",
            'status': 'Success'
        })
    # Interviews scheduled
    new_interviews = Interview.query.order_by(Interview.created_at.desc()).limit(5).all()
    for i in new_interviews:
        activities.append({
            'timestamp': i.created_at,
            'role': 'HR Coordinator',
            'event': f"Scheduled {i.interview_type} mock for {i.candidate.full_name}",
            'status': i.status
        })

    # Sort all events by timestamp descending and slice top 5
    activities.sort(key=lambda x: x['timestamp'] or datetime.min, reverse=True)
    activities = activities[:5]

    # Candidate Management List
    candidates = User.query.filter_by(role='Candidate').order_by(User.created_at.desc()).all()

    # Analytics Calculations
    completed_interviews = Interview.query.filter_by(status='Completed').all()
    if completed_interviews:
        avg_interview_score = int(sum(i.score_overall for i in completed_interviews) / len(completed_interviews))
        highest_score = max(i.score_overall for i in completed_interviews)
        lowest_score = min(i.score_overall for i in completed_interviews)
    else:
        avg_interview_score = 0
        highest_score = 0
        lowest_score = 0

    # Resume Score Bins
    resume_bins = [0, 0, 0, 0, 0]
    all_resumes = Resume.query.all()
    for r in all_resumes:
        if r.analyzed_at:
            score = r.resume_score or 0
            if score <= 20: resume_bins[0] += 1
            elif score <= 40: resume_bins[1] += 1
            elif score <= 60: resume_bins[2] += 1
            elif score <= 80: resume_bins[3] += 1
            else: resume_bins[4] += 1

    # Interview Score Bins
    interview_bins = [0, 0, 0, 0, 0]
    for i in completed_interviews:
        score = i.score_overall or 0
        if score <= 20: interview_bins[0] += 1
        elif score <= 40: interview_bins[1] += 1
        elif score <= 60: interview_bins[2] += 1
        elif score <= 80: interview_bins[3] += 1
        else: interview_bins[4] += 1

    # Counts of status
    selected_count = Interview.query.filter_by(status='Completed', recommendation='Selected').count()
    on_hold_count = Interview.query.filter_by(status='Completed', recommendation='On Hold').count()
    rejected_count = Interview.query.filter_by(status='Completed', recommendation='Rejected').count()

    scheduled_count = Interview.query.filter_by(status='Scheduled').count()
    completed_count = Interview.query.filter_by(status='Completed').count()
    cancelled_count = Interview.query.filter_by(status='Cancelled').count()

    return render_template(
        'admin_dashboard.html', 
        user=user, 
        stats=stats, 
        activities=activities, 
        candidates=candidates,
        avg_interview_score=avg_interview_score,
        highest_score=highest_score,
        lowest_score=lowest_score,
        resume_bins=resume_bins,
        interview_bins=interview_bins,
        selected_count=selected_count,
        on_hold_count=on_hold_count,
        rejected_count=rejected_count,
        scheduled_count=scheduled_count,
        completed_count=completed_count,
        cancelled_count=cancelled_count
    )

# API Endpoint to fetch candidate Q&A for admin modal
@app.route('/admin/candidate/<int:user_id>/answers')
def admin_candidate_answers(user_id):
    user = get_logged_in_user()
    if not user or user.role != 'Admin':
        return jsonify({"success": False, "error": "Unauthorized Access"}), 403

    candidate = db.session.get(User, user_id)
    if not candidate or candidate.role != 'Candidate':
        return jsonify({"success": False, "error": "Candidate not found"}), 404

    # Extract resume analysis data
    resume_data = None
    if candidate.resume and candidate.resume.analyzed_at:
        try:
            resume_data = {
                "score": candidate.resume.resume_score,
                "skills": candidate.resume.skills_detected,
                "missing": candidate.resume.missing_skills,
                "roles": candidate.resume.job_roles,
                "strengths": json.loads(candidate.resume.strengths) if candidate.resume.strengths else [],
                "weaknesses": json.loads(candidate.resume.weaknesses) if candidate.resume.weaknesses else [],
                "suggestions": json.loads(candidate.resume.suggestions) if candidate.resume.suggestions else []
            }
        except Exception:
            resume_data = None

    answers_list = []
    interviews = Interview.query.filter_by(candidate_id=user_id).all()
    for interview in interviews:
        for ans in interview.answers:
            answers_list.append({
                "interview_type": interview.interview_type,
                "date": interview.interview_date,
                "question": ans.question_text,
                "answer": ans.answer_text,
                "submitted_at": ans.submitted_at.strftime('%Y-%m-%d %H:%M:%S') if ans.submitted_at else '',
                "tech_score": interview.score_technical,
                "comm_score": interview.score_communication,
                "prob_score": interview.score_problem_solving,
                "overall_score": interview.score_overall,
                "recommendation": interview.recommendation
            })

    return jsonify({
        "success": True, 
        "candidate_name": candidate.full_name, 
        "resume_data": resume_data,
        "answers": answers_list
    })

@app.route('/dashboard/hr')
def hr_dashboard():
    user = get_logged_in_user()
    if not user:
        flash('Please log in to access the HR dashboard.', 'warning')
        return redirect(url_for('login'))
    if user.role != 'HR':
        flash('Unauthorized access. Redirected to your respective dashboard.', 'danger')
        return redirect_to_dashboard(user.role)

    # Search candidates query
    search_query = request.args.get('q', '').strip()
    candidates_query = User.query.filter_by(role='Candidate')
    
    if search_query:
        candidates_query = candidates_query.filter(
            (User.full_name.contains(search_query)) | (User.email.contains(search_query))
        )
    candidates = candidates_query.all()

    # Fetch interviews scheduled by this HR
    interviews = Interview.query.filter_by(hr_id=user.id).order_by(Interview.interview_date, Interview.interview_time).all()

    # Dropdown candidate list (all active candidates)
    all_candidates = User.query.filter_by(role='Candidate').all()

    return render_template(
        'hr_dashboard.html', 
        user=user, 
        candidates=candidates, 
        search_query=search_query, 
        interviews=interviews,
        all_candidates=all_candidates
    )

# HR schedule interview POST route
@app.route('/dashboard/hr/schedule_interview', methods=['POST'])
def hr_schedule_interview():
    user = get_logged_in_user()
    if not user or user.role != 'HR':
        flash('Unauthorized. Only HR coordinators can schedule interviews.', 'danger')
        return redirect(url_for('login'))

    candidate_id = request.form.get('candidate_id')
    interview_date = request.form.get('interview_date')
    interview_time = request.form.get('interview_time')
    interview_type = request.form.get('interview_type')
    duration = request.form.get('duration')
    meeting_link = request.form.get('meeting_link')

    # Fields presence check
    if not candidate_id or not interview_date or not interview_time or not interview_type or not duration or not meeting_link:
        flash('All scheduling fields are required.', 'danger')
        return redirect(url_for('hr_dashboard'))

    try:
        duration_mins = int(duration)
        candidate_id_val = int(candidate_id)
    except ValueError:
        flash('Invalid duration or candidate id format.', 'danger')
        return redirect(url_for('hr_dashboard'))

    # Validate date and time (Ensure it is in the future)
    try:
        scheduled_dt = datetime.strptime(f"{interview_date} {interview_time}", "%Y-%m-%d %H:%M")
        if scheduled_dt < datetime.now():
            flash('Cannot schedule interviews in the past.', 'danger')
            return redirect(url_for('hr_dashboard'))
    except ValueError:
        flash('Invalid date or time formats provided.', 'danger')
        return redirect(url_for('hr_dashboard'))

    # Prevent duplicate interviews for candidate at the same time
    dup_candidate = Interview.query.filter_by(
        candidate_id=candidate_id_val, 
        interview_date=interview_date, 
        interview_time=interview_time, 
        status='Scheduled'
    ).first()
    if dup_candidate:
        flash('This candidate already has an interview scheduled at this date and time.', 'danger')
        return redirect(url_for('hr_dashboard'))

    # Prevent duplicate interviews for HR coordinator at the same time
    dup_hr = Interview.query.filter_by(
        hr_id=user.id, 
        interview_date=interview_date, 
        interview_time=interview_time, 
        status='Scheduled'
    ).first()
    if dup_hr:
        flash('You already have an interview scheduled at this date and time.', 'danger')
        return redirect(url_for('hr_dashboard'))

    # Save to SQLite db
    new_interview = Interview(
        candidate_id=candidate_id_val,
        hr_id=user.id,
        interview_date=interview_date,
        interview_time=interview_time,
        interview_type=interview_type,
        duration=duration_mins,
        meeting_link=meeting_link,
        status='Scheduled'
    )

    try:
        db.session.add(new_interview)
        db.session.commit()
        flash('Interview scheduled successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash('An error occurred while saving the interview.', 'danger')

    return redirect(url_for('hr_dashboard'))

# HR Cancel Interview Route
@app.route('/dashboard/hr/cancel_interview/<int:id>', methods=['POST'])
def hr_cancel_interview(id):
    user = get_logged_in_user()
    if not user or user.role != 'HR':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('login'))

    interview = db.session.get(Interview, id)
    if not interview or interview.hr_id != user.id:
        flash('Interview schedule not found or unauthorized to edit.', 'danger')
        return redirect(url_for('hr_dashboard'))

    interview.status = 'Cancelled'
    try:
        db.session.commit()
        flash('Interview status changed to Cancelled.', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Error updating interview status.', 'danger')

    return redirect(url_for('hr_dashboard'))

# HR Complete Interview Route
@app.route('/dashboard/hr/complete_interview/<int:id>', methods=['POST'])
def hr_complete_interview(id):
    user = get_logged_in_user()
    if not user or user.role != 'HR':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('login'))

    interview = db.session.get(Interview, id)
    if not interview or interview.hr_id != user.id:
        flash('Interview schedule not found or unauthorized to edit.', 'danger')
        return redirect(url_for('hr_dashboard'))

    interview.status = 'Completed'
    try:
        db.session.commit()
        flash('Interview status changed to Completed.', 'success')
    except Exception as e:
        db.session.rollback()
        flash('Error updating interview status.', 'danger')

    return redirect(url_for('hr_dashboard'))

# Email Helper Function using Flask-Mail
def send_result_email(interview):
    try:
        candidate = interview.candidate
        resume_score = candidate.resume.resume_score if (candidate.resume and candidate.resume.analyzed_at) else 'N/A'
        
        subject = f"Interview Result: {interview.interview_type} mock session"
        recipient = candidate.email
        
        body = f"""Dear {candidate.full_name},

Thank you for participating in the simulated {interview.interview_type} mock session.

Here are your evaluation details:
- Candidate Name: {candidate.full_name}
- Resume Score: {resume_score}/100
- Interview Score: {interview.score_overall}/100
- Final Decision: {interview.recommendation}

HR Remarks:
{interview.hr_remarks or "No remarks provided."}

Should you have any questions, please reach out to your HR coordinator.

Best regards,
The IntervAI Team"""

        msg = Message(subject=subject, recipients=[recipient], body=body)
        mail.send(msg)
        return True
    except Exception as e:
        print(f"Gracefully handled Flask-Mail delivery failure exception: {e}")
        return False

# HR Update Interview Result & Send Notification POST route
@app.route('/dashboard/hr/interview/<int:id>/update_result', methods=['POST'])
def hr_update_interview_result(id):
    user = get_logged_in_user()
    if not user or user.role != 'HR':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('login'))

    interview = db.session.get(Interview, id)
    if not interview or interview.hr_id != user.id:
        flash('Interview not found or unauthorized.', 'danger')
        return redirect(url_for('hr_dashboard'))

    recommendation = request.form.get('recommendation')
    hr_remarks = request.form.get('hr_remarks')

    if recommendation not in ['Selected', 'On Hold', 'Rejected']:
        flash('Invalid evaluation status value.', 'danger')
        return redirect(url_for('hr_dashboard'))

    interview.recommendation = recommendation
    interview.hr_remarks = hr_remarks

    # Send result notification email to candidate
    email_success = send_result_email(interview)

    try:
        db.session.commit()
        if email_success:
            flash(f"Interview result updated to '{recommendation}' and email notification sent successfully to {interview.candidate.full_name}!", 'success')
        else:
            flash(f"Interview result updated to '{recommendation}', but the email notification failed to send. Please check your SMTP environment variables.", 'warning')
    except Exception as e:
        db.session.rollback()
        flash('An error occurred while saving evaluation scores.', 'danger')

    return redirect(url_for('hr_dashboard'))

@app.route('/dashboard/candidate')
def candidate_dashboard():
    user = get_logged_in_user()
    if not user:
        flash('Please log in to access the candidate dashboard.', 'warning')
        return redirect(url_for('login'))
    if user.role != 'Candidate':
        flash('Unauthorized access. Redirected to your respective dashboard.', 'danger')
        return redirect_to_dashboard(user.role)

    # Fetch scheduled interviews for candidate
    interviews = Interview.query.filter_by(candidate_id=user.id).order_by(Interview.interview_date, Interview.interview_time).all()

    # Load list-converted parameters for resume analysis UI
    strengths_list = []
    weaknesses_list = []
    suggestions_list = []
    if user.resume and user.resume.analyzed_at:
        try:
            strengths_list = json.loads(user.resume.strengths) if user.resume.strengths else []
            weaknesses_list = json.loads(user.resume.weaknesses) if user.resume.weaknesses else []
            suggestions_list = json.loads(user.resume.suggestions) if user.resume.suggestions else []
        except Exception:
            strengths_list = []
            weaknesses_list = []
            suggestions_list = []

    return render_template(
        'candidate_dashboard.html', 
        user=user, 
        interviews=interviews,
        strengths_list=strengths_list,
        weaknesses_list=weaknesses_list,
        suggestions_list=suggestions_list
    )

# Candidate Profile Editor Route
@app.route('/dashboard/candidate/profile', methods=['GET', 'POST'])
def candidate_profile():
    user = get_logged_in_user()
    if not user:
        flash('Please log in to access this page.', 'warning')
        return redirect(url_for('login'))
    if user.role != 'Candidate':
        flash('Unauthorized access.', 'danger')
        return redirect_to_dashboard(user.role)

    if request.method == 'POST':
        full_name = request.form.get('full_name')
        phone_number = request.form.get('phone_number')
        skills = request.form.get('skills')
        education = request.form.get('education')
        experience = request.form.get('experience')

        # Form validations
        if not full_name:
            flash('Full Name is required.', 'danger')
            return render_template('candidate_profile.html', user=user)

        # Update candidate fields
        user.full_name = full_name
        user.phone_number = phone_number
        user.skills = skills
        user.education = education
        user.experience = experience

        try:
            db.session.commit()
            flash('Profile updated successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('An error occurred while updating your profile.', 'danger')

        return redirect(url_for('candidate_profile'))

    return render_template('candidate_profile.html', user=user)

# Resume Upload Route
@app.route('/dashboard/candidate/upload_resume', methods=['POST'])
def upload_resume():
    user = get_logged_in_user()
    if not user:
        flash('Please log in to upload your resume.', 'warning')
        return redirect(url_for('login'))
    if user.role != 'Candidate':
        flash('Only candidates can upload resumes.', 'danger')
        return redirect_to_dashboard(user.role)

    if 'resume' not in request.files:
        flash('No file upload key found.', 'danger')
        return redirect(url_for('candidate_dashboard'))

    file = request.files['resume']
    if file.filename == '':
        flash('No file selected.', 'danger')
        return redirect(url_for('candidate_dashboard'))

    # Validate PDF extension only
    if file and file.filename.lower().endswith('.pdf'):
        # Secure naming convention (user_{id}_resume.pdf) to support replacement
        filename = f"user_{user.id}_resume.pdf"
        filepath = os.path.join(app.config['UPLOAD_RESUMES_FOLDER'], filename)
        
        try:
            file.save(filepath)
            
            # Record/Update the database entry
            resume_record = Resume.query.filter_by(user_id=user.id).first()
            if resume_record:
                resume_record.filename = filename
                resume_record.uploaded_at = datetime.utcnow()
            else:
                new_resume = Resume(user_id=user.id, filename=filename)
                db.session.add(new_resume)
            
            db.session.commit()
            flash('Resume uploaded successfully!', 'success')
        except Exception as e:
            db.session.rollback()
            flash('An error occurred while saving resume metadata.', 'danger')
    else:
        flash('Invalid file type. Only PDF files are accepted.', 'danger')

    return redirect(url_for('candidate_dashboard'))

# Resume Download Route
@app.route('/dashboard/candidate/download_resume')
def download_resume():
    user = get_logged_in_user()
    if not user:
        flash('Please log in to download files.', 'warning')
        return redirect(url_for('login'))
    
    resume_record = Resume.query.filter_by(user_id=user.id).first()
    if not resume_record:
        flash('No resume found.', 'warning')
        return redirect_to_dashboard(user.role)
    
    return send_from_directory(
        app.config['UPLOAD_RESUMES_FOLDER'],
        resume_record.filename,
        as_attachment=True
    )

# Candidate Interview Session Router
@app.route('/interview/<int:id>')
def candidate_interview(id):
    user = get_logged_in_user()
    if not user or user.role != 'Candidate':
        flash('Please log in to access your interview session.', 'warning')
        return redirect(url_for('login'))

    interview = db.session.get(Interview, id)
    if not interview or interview.candidate_id != user.id:
        flash('Interview session not found.', 'danger')
        return redirect(url_for('candidate_dashboard'))

    # Restrict taking interviews that are not Scheduled (e.g. Completed or Cancelled)
    if interview.status != 'Scheduled':
        flash(f'This interview session cannot be joined because it is currently: {interview.status}.', 'warning')
        return redirect(url_for('candidate_dashboard'))

    # Load dynamic, role-aligned mock questions based on type
    questions = []
    if interview.interview_type == 'Technical':
        questions = [
            "Explain the difference between SQL and NoSQL databases.",
            "What are Python decorator functions and how do they work?",
            "Explain the concept of RESTful APIs and HTTP status codes."
        ]
    elif interview.interview_type == 'HR':
        questions = [
            "Tell me about a challenging project you worked on and how you handled difficulties.",
            "Why do you want to join our company?",
            "Where do you see yourself in five years?"
        ]
    else:  # Aptitude
        questions = [
            "A train traveling at 60 km/h passes a post in 9 seconds. What is the length of the train?",
            "Complete the series: 2, 6, 12, 20, 30, ...?",
            "If a work is completed by 8 workers in 15 days, how many days will 6 workers take to complete the same work?"
        ]

    return render_template('interview.html', user=user, interview=interview, questions=questions)

# Submit Candidate Interview Answers
@app.route('/interview/<int:id>/submit', methods=['POST'])
def candidate_interview_submit(id):
    user = get_logged_in_user()
    if not user or user.role != 'Candidate':
        return jsonify({"success": False, "error": "Unauthorized"}), 403

    interview = db.session.get(Interview, id)
    if not interview or interview.candidate_id != user.id:
        return jsonify({"success": False, "error": "Interview session not found"}), 404

    if interview.status != 'Scheduled':
        return jsonify({"success": False, "error": "Interview is not active"}), 400

    data = request.get_json()
    if not data or 'answers' not in data:
        return jsonify({"success": False, "error": "Invalid payload data"}), 400

    try:
        # Loop through answers and write to SQLite db
        for ans in data['answers']:
            new_answer = InterviewAnswer(
                interview_id=id,
                question_text=ans.get('question', ''),
                answer_text=ans.get('answer', '')
            )
            db.session.add(new_answer)
        
        # Rule-based evaluation metrics calculation
        tech_score = 50
        comm_score = 50
        prob_score = 50

        answers_list = data.get('answers', [])
        total_answers = len(answers_list)
        
        if total_answers > 0:
            char_lengths = []
            word_counts = []
            sentence_counts = []
            combined_answers_text = ""

            for ans in answers_list:
                ans_text = ans.get('answer', '').strip()
                combined_answers_text += " " + ans_text.lower()
                char_lengths.append(len(ans_text))
                words = ans_text.split()
                word_counts.append(len(words))
                # Count sentence marks
                sentences = re.split(r'[.!?]+', ans_text)
                sentences = [s for s in sentences if s.strip()]
                sentence_counts.append(len(sentences))

            avg_char_length = sum(char_lengths) / total_answers
            avg_word_count = sum(word_counts) / total_answers
            avg_sentence_count = sum(sentence_counts) / total_answers

            # 1. Technical Score Calculation
            if avg_char_length > 100:
                tech_score += 15
            elif avg_char_length > 50:
                tech_score += 8
            elif avg_char_length < 15:
                tech_score -= 20

            if interview.interview_type == 'Technical':
                tech_keywords = ['database', 'sql', 'nosql', 'decorator', 'python', 'rest', 'api', 'http', 'key', 'index', 'query', 'function', 'class']
                matches = sum(1 for kw in tech_keywords if kw in combined_answers_text)
                tech_score += min(matches * 4, 30)
            elif interview.interview_type == 'HR':
                hr_keywords = ['challenge', 'project', 'team', 'conflict', 'learning', 'goal', 'five years', 'future', 'work', 'solve']
                matches = sum(1 for kw in hr_keywords if kw in combined_answers_text)
                tech_score += min(matches * 4, 30)
            else: # Aptitude
                if '150' in combined_answers_text:
                    tech_score += 12
                if '42' in combined_answers_text:
                    tech_score += 12
                if '20' in combined_answers_text:
                    tech_score += 12

            # 2. Communication Score Calculation
            if avg_word_count > 25:
                comm_score += 15
            elif avg_word_count > 12:
                comm_score += 8
            
            if avg_sentence_count >= 2:
                comm_score += 15
            elif avg_sentence_count >= 1:
                comm_score += 5

            professional_words = ['specifically', 'furthermore', 'therefore', 'consequently', 'firstly', 'secondly', 'instance', 'example', 'process', 'approach']
            prof_matches = sum(1 for kw in professional_words if kw in combined_answers_text)
            comm_score += min(prof_matches * 3, 20)

            if avg_char_length < 15:
                comm_score -= 25

            # 3. Problem Solving Score Calculation
            analytical_words = ['because', 'analyze', 'structure', 'how', 'why', 'solve', 'resolution', 'logic', 'determine', 'calculate']
            anal_matches = sum(1 for kw in analytical_words if kw in combined_answers_text)
            prob_score += min(anal_matches * 4, 25)

            if interview.interview_type == 'Aptitude':
                math_matches = 0
                if '150' in combined_answers_text:
                    math_matches += 1
                if '42' in combined_answers_text:
                    math_matches += 1
                if '20' in combined_answers_text:
                    math_matches += 1
                prob_score += math_matches * 10
            else:
                if avg_char_length > 120:
                    prob_score += 15

            tech_score = min(max(int(tech_score), 0), 100)
            comm_score = min(max(int(comm_score), 0), 100)
            prob_score = min(max(int(prob_score), 0), 100)

        overall_score = int((tech_score + comm_score + prob_score) / 3)
        
        recommendation = 'Rejected'
        if overall_score >= 75:
            recommendation = 'Selected'
        elif overall_score >= 50:
            recommendation = 'On Hold'

        # Update interview fields
        interview.score_technical = tech_score
        interview.score_communication = comm_score
        interview.score_problem_solving = prob_score
        interview.score_overall = overall_score
        interview.recommendation = recommendation
        
        # Complete status transition
        interview.status = 'Completed'
        db.session.commit()
        
        # Trigger success flash for redirect page
        flash('Mock interview completed! Your answers and AI scores have been saved.', 'success')
        return jsonify({"success": True})
    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "error": str(e)}), 500

# Resume Analyzer Logic (Rule-based AI)
def analyze_resume_file(filepath):
    extracted_text = ""
    try:
        reader = PdfReader(filepath)
        for page in reader.pages:
            text = page.extract_text()
            if text:
                extracted_text += text + "\n"
    except Exception as e:
        print("PDF text extraction exception:", e)
        extracted_text = ""

    text_lower = extracted_text.lower()
    
    # Predefined skill vocabulary
    predefined_skills = [
        "Python", "Java", "C", "C++", "HTML", "CSS", "JavaScript", 
        "SQL", "MySQL", "Flask", "Django", "Machine Learning", 
        "AI", "Data Science", "Git", "Docker", "Linux"
    ]

    detected = []
    missing = []
    for skill in predefined_skills:
        pattern = re.escape(skill.lower())
        if skill.lower() in ['c', 'c++', 'ai']:
            if skill.lower() == 'c':
                match = re.search(r'\b[cC]\b', extracted_text)
            elif skill.lower() == 'c++':
                match = re.search(r'[cC]\+\+', extracted_text)
            else: # ai
                match = re.search(r'\b[aA][iI]\b', extracted_text)
        else:
            match = re.search(r'\b' + pattern + r'\b', text_lower)

        if match:
            detected.append(skill)
        else:
            missing.append(skill)

    # Calculate Evaluation Strength Score
    score = 40  # base starting score
    score += len(detected) * 5  # up to 85 max base
    if "Flask" in detected or "Django" in detected:
        score += 5
    if "Git" in detected:
        score += 5
    if "Docker" in detected:
        score += 5

    experience_keywords = ["experience", "experience", "intern", "developer", "engineer", "analyst", "project"]
    has_exp = any(kw in text_lower for kw in experience_keywords)
    if has_exp:
        score += 5
    
    score = min(max(score, 0), 100)

    # Strengths, weaknesses and recommendations logs
    strengths = []
    weaknesses = []
    suggestions = []
    job_roles = []

    if len(detected) >= 6:
        strengths.append("Demonstrates a broad technical skill vocabulary across multiple stacks.")
    if "Flask" in detected or "Django" in detected:
        strengths.append("Strong foundation in back-end web frameworks (Flask/Django).")
    if "Git" in detected:
        strengths.append("Proficient with standard team collaboration and version control (Git).")
    if "Machine Learning" in detected or "AI" in detected or "Data Science" in detected:
        strengths.append("Exposure to data analytics and intelligent systems algorithms.")
    if "Docker" in detected or "Linux" in detected:
        strengths.append("Familiarity with containerization and system level operations (Docker/Linux).")
    if not strengths:
        strengths.append("Clear layout highlighting basic academic or initial technology stack.")

    if "Git" not in detected:
        weaknesses.append("Lack of highlighted experience with source control tools (Git).")
    if "Docker" not in detected:
        weaknesses.append("No cloud deployment or containerization exposure listed (Docker).")
    if len(detected) < 4:
        weaknesses.append("Technical skillset matches a narrow project scope.")
    if "SQL" not in detected and "MySQL" not in detected:
        weaknesses.append("Relational database concepts are not explicitly showcased.")
    if not weaknesses:
        weaknesses.append("None identified. Technical keywords look standard for this role level.")

    if "Git" not in detected:
        suggestions.append("Learn Git and publish your portfolio projects on GitHub or GitLab to prove team workflow proficiency.")
    if "Docker" not in detected:
        suggestions.append("Build containerized apps with Docker to demonstrate familiarity with cloud-native architectures.")
    if "SQL" not in detected and "MySQL" not in detected:
        suggestions.append("Incorporate basic database projects showing SQL queries or schemas optimization skills.")
    suggestions.append("Quantify project bullet points with outcomes (e.g., 'Optimized response query speeds by 30%').")

    if "Python" in detected or "Flask" in detected or "Django" in detected or "SQL" in detected:
        job_roles.append("Backend Developer")
    if "Machine Learning" in detected or "AI" in detected or "Data Science" in detected:
        job_roles.append("Data Science Associate")
    if "HTML" in detected or "CSS" in detected or "JavaScript" in detected:
        job_roles.append("Frontend Developer")
    if "Java" in detected or "C++" in detected:
        job_roles.append("Software Engineer Associate")
    if not job_roles:
        job_roles.append("Junior Technology Consultant")

    return {
        "score": score,
        "skills_detected": ", ".join(detected),
        "missing_skills": ", ".join(missing),
        "strengths": json.dumps(strengths),
        "weaknesses": json.dumps(weaknesses),
        "suggestions": json.dumps(suggestions),
        "job_roles": ", ".join(job_roles),
        "extracted_text": extracted_text
    }

# Candidate Resume Analysis execution trigger POST route
@app.route('/dashboard/candidate/analyze_resume', methods=['POST'])
def candidate_analyze_resume():
    user = get_logged_in_user()
    if not user or user.role != 'Candidate':
        flash('Unauthorized.', 'danger')
        return redirect(url_for('login'))

    resume = Resume.query.filter_by(user_id=user.id).first()
    if not resume:
        flash('Please upload your resume PDF first.', 'warning')
        return redirect(url_for('candidate_dashboard'))

    filepath = os.path.join(app.config['UPLOAD_RESUMES_FOLDER'], resume.filename)
    if not os.path.exists(filepath):
        flash('Uploaded resume file not found on disk.', 'danger')
        return redirect(url_for('candidate_dashboard'))

    # Run local analysis
    analysis = analyze_resume_file(filepath)
    
    resume.resume_score = analysis['score']
    resume.skills_detected = analysis['skills_detected']
    resume.missing_skills = analysis['missing_skills']
    resume.strengths = analysis['strengths']
    resume.weaknesses = analysis['weaknesses']
    resume.suggestions = analysis['suggestions']
    resume.job_roles = analysis['job_roles']
    resume.extracted_text = analysis['extracted_text']
    resume.analyzed_at = datetime.utcnow()

    try:
        db.session.commit()
        flash('Resume analyzed successfully by local AI parser!', 'success')
    except Exception as e:
        db.session.rollback()
        flash('An error occurred during resume analysis.', 'danger')

    return redirect(url_for('candidate_dashboard'))

# Helper function to route based on user roles
def redirect_to_dashboard(role):
    if role == 'Admin':
        return redirect(url_for('admin_dashboard'))
    elif role == 'HR':
        return redirect(url_for('hr_dashboard'))
    elif role == 'Candidate':
        return redirect(url_for('candidate_dashboard'))
    else:
        return redirect(url_for('index'))

if __name__ == '__main__':
    with app.app_context():
        import models
        db.create_all()
        # Auto alter table schemas for sqlite dynamic migrations
        try:
            engine = db.engine
            with engine.connect() as conn:
                # 1. Resumes table alter check
                cursor_res = conn.exec_driver_sql("PRAGMA table_info(resumes)")
                columns_res = [row[1] for row in cursor_res.fetchall()]
                if 'resume_score' not in columns_res:
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN resume_score INTEGER DEFAULT 0")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN skills_detected TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN missing_skills TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN strengths TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN weaknesses TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN suggestions TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN job_roles TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN extracted_text TEXT")
                    conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN analyzed_at DATETIME")
                
                # 2. Interviews table alter check
                cursor_int = conn.exec_driver_sql("PRAGMA table_info(interviews)")
                columns_int = [row[1] for row in cursor_int.fetchall()]
                if 'score_overall' not in columns_int:
                    conn.exec_driver_sql("ALTER TABLE interviews ADD COLUMN score_technical INTEGER DEFAULT 0")
                    conn.exec_driver_sql("ALTER TABLE interviews ADD COLUMN score_communication INTEGER DEFAULT 0")
                    conn.exec_driver_sql("ALTER TABLE interviews ADD COLUMN score_problem_solving INTEGER DEFAULT 0")
                    conn.exec_driver_sql("ALTER TABLE interviews ADD COLUMN score_overall INTEGER DEFAULT 0")
                    conn.exec_driver_sql("ALTER TABLE interviews ADD COLUMN recommendation VARCHAR(20) DEFAULT 'Pending'")
                if 'hr_remarks' not in columns_int:
                    conn.exec_driver_sql("ALTER TABLE interviews ADD COLUMN hr_remarks TEXT")
                
                conn.commit()
        except Exception as ex:
            print("Auto migration column check exception:", ex)
    app.run(debug=True)
