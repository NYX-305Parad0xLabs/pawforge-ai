from pawforge_ai.domain import database


if __name__ == "__main__":
    database.init_db()
    print("Database schema created.")
