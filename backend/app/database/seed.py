from .models import SessionLocal, ScamNumber

def seed_scam_numbers():
    """Seed initial scam numbers from MCMC Malaysia"""
    scam_numbers = [
        "0123456789",  # Replace with real MCMC numbers
        "0198765432",
        # ... add more from MCMC list
    ]
    
    session = SessionLocal()
    for number in scam_numbers:
        existing = session.query(ScamNumber).filter_by(phone_number=number).first()
        if not existing:
            scam = ScamNumber(phone_number=number, source="MCMC")
            session.add(scam)
    session.commit()
    session.close()

if __name__ == "__main__":
    seed_scam_numbers()