"""12 RUAS Student Knowledge Hub categories, keyword rules, and verified placeholders.

Never invents unverified university policies, percentages, deadlines, or contacts.
Missing official policies are represented with explicit placeholder entries until
official university PDF/DOCX/TXT documents are uploaded.
"""

from typing import Dict, List, Tuple

RUAS_CATEGORIES: List[Dict[str, object]] = [
    {
        "name": "Academic Regulations",
        "description": "Course structures, degree rules, credit requirements, prerequisites, and department policies.",
        "keywords": ["regulation", "regulations", "course", "courses", "subject", "subjects", "credit", "credits", "syllabus", "curriculum", "academic", "prerequisite", "prerequisites", "requires", "department", "program", "teaches", "professor", "faculty"],
    },
    {
        "name": "Attendance Requirements",
        "description": "Minimum attendance thresholds, condonation criteria, and medical leave procedures.",
        "keywords": ["attendance", "absent", "presence", "condonation", "shortage", "medical", "leave", "percentage", "detained"],
    },
    {
        "name": "Examination Guidelines",
        "description": "Semester-end examination schedules, registration deadlines, hall tickets, and grading rules.",
        "keywords": ["exam", "exams", "examination", "hall", "ticket", "registration", "backlog", "revaluation", "supplementary", "grade", "grading", "cgpa", "sgpa", "result", "see"],
    },
    {
        "name": "Internal Assessments",
        "description": "Continuous internal evaluation (CIE), mid-term tests, quizzes, and weightage distribution.",
        "keywords": ["internal", "assessment", "assessments", "cie", "test", "midterm", "quiz", "sessional", "weightage", "marks"],
    },
    {
        "name": "Assignment Guidelines",
        "description": "Submission formats, deadlines, late-submission rules, and academic integrity policies.",
        "keywords": ["assignment", "assignments", "submission", "submit", "plagiarism", "rubric", "report", "project"],
    },
    {
        "name": "Academic Calendar",
        "description": "Semester start/end dates, holidays, registration windows, and convocation schedules.",
        "keywords": ["calendar", "semester", "offered", "schedule", "timetable", "holiday", "vacation", "term", "academic year", "commencement"],
    },
    {
        "name": "Library Regulations",
        "description": "Book borrowing limits, library hours, digital repositories, and overdue fine policies.",
        "keywords": ["library", "book", "books", "borrow", "borrowing", "return", "fine", "journal", "catalog", "reading room"],
    },
    {
        "name": "Placement Guidelines",
        "description": "Campus recruitment eligibility, placement registration, resume policies, and company drives.",
        "keywords": ["placement", "placements", "recruit", "recruitment", "job", "career", "interview", "package", "offer", "company", "eligible", "eligibility"],
    },
    {
        "name": "Internship Information",
        "description": "Mandatory industrial training, internship credits, NOC requests, and mentor evaluations.",
        "keywords": ["internship", "internships", "intern", "training", "industry", "noc", "stipend", "mentor"],
    },
    {
        "name": "Scholarship Information",
        "description": "Merit scholarships, government fee concessions, eligibility criteria, and renewal rules.",
        "keywords": ["scholarship", "scholarships", "fee", "concession", "waiver", "grant", "stipend", "merit", "financial", "aid"],
    },
    {
        "name": "Campus Facilities",
        "description": "Academic blocks, laboratories, hostels, transport, sports, Wi-Fi, and campus locations.",
        "keywords": ["facility", "facilities", "campus", "located", "location", "block", "building", "hostel", "lab", "laboratory", "wifi", "canteen", "transport", "cafeteria", "office"],
    },
    {
        "name": "Student Services",
        "description": "Counseling, ID cards, bonafide certificates, grievance redressal, and student support desks.",
        "keywords": ["service", "services", "counseling", "certificate", "bonafide", "grievance", "helpline", "support", "mentor", "id card", "welfare"],
    },
]

CATEGORY_NAMES: List[str] = [str(c["name"]) for c in RUAS_CATEGORIES]

# Clearly marked placeholders for unverified university policies until official docs are uploaded.
PLACEHOLDER_FACTS: List[Tuple[str, str, str, str]] = [
    (
        "Attendance Requirements",
        "Attendance Requirements",
        "Minimum Attendance Policy",
        "[Placeholder: Upload official RUAS Attendance Regulations document to populate verified percentage and condonation rules]",
    ),
    (
        "Examination Guidelines",
        "Examination",
        "Registration Deadline & Hall Ticket Rule",
        "[Placeholder: Upload official RUAS Examination Guidelines PDF/DOCX/TXT to populate verified deadlines and rules]",
    ),
    (
        "Internal Assessments",
        "Internal Assessments",
        "CIE Weightage Policy",
        "[Placeholder: Upload official RUAS Internal Assessment circular to populate verified CIE component weightage]",
    ),
    (
        "Assignment Guidelines",
        "Assignment Guidelines",
        "Submission & Plagiarism Policy",
        "[Placeholder: Upload official RUAS Assignment Guidelines document to populate verified submission rules]",
    ),
    (
        "Academic Calendar",
        "Academic Calendar",
        "Official Semester Dates",
        "[Placeholder: Upload official RUAS Academic Calendar document to populate verified semester dates and holidays]",
    ),
    (
        "Library Regulations",
        "Library",
        "Borrowing Quota & Timings",
        "[Placeholder: Upload official RUAS Library Regulations document to populate verified book limits and hours]",
    ),
    (
        "Placement Guidelines",
        "Placement Cell",
        "Placement Eligibility Policy",
        "[Placeholder: Upload official RUAS Placement Policy document to populate verified CGPA and offer limits]",
    ),
    (
        "Internship Information",
        "Internship",
        "Mandatory Internship Duration & Credits",
        "[Placeholder: Upload official RUAS Internship Guidelines document to populate verified duration and credit rules]",
    ),
    (
        "Scholarship Information",
        "Scholarship",
        "Eligibility & Application Window",
        "[Placeholder: Upload official RUAS Scholarship Notice to populate verified eligibility criteria and deadlines]",
    ),
    (
        "Student Services",
        "Student Services",
        "Helpdesk & Certificate Process",
        "[Placeholder: Upload official RUAS Student Handbook / Services guide to populate verified contact desks and procedures]",
    ),
]
