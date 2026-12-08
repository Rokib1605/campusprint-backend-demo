import argparse
from getpass import getpass

from dotenv import load_dotenv
from email_validator import EmailNotValidError

from app.auth_config import AuthSettings
from app.auth_store import AuthStore
from app.auth_views import email_address, password_is_valid


def main():
    parser = argparse.ArgumentParser(description="Create a CampusPrint administrator")
    parser.add_argument("email")
    args = parser.parse_args()
    try:
        email = email_address(args.email)
    except EmailNotValidError:
        parser.error("Enter a valid email address.")
    password = getpass("New administrator password: ")
    if not password_is_valid(password):
        parser.error("Use 15 to 128 characters.")
    if getpass("Confirm password: ") != password:
        parser.error("The passwords must match.")

    load_dotenv()
    settings = AuthSettings.from_env()
    settings.validate()
    accounts = AuthStore(settings)
    accounts.initialize()
    if not accounts.create_user(email, password, role="ADMIN"):
        parser.error("That email already has an account. Choose an unused administrator email.")
    print(f"Created administrator {email}.")


if __name__ == "__main__":
    main()
