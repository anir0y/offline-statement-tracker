I want to build a finincial tracker which have a pass.conf file for PDF passwords,
Bank statement:
the framework will accept statement uploads via UI and recognize the bank either using the name or last 4 digit of account number, then use password to unlock, read the transactions. 

credit card statement: 
the framework will accept statement uploads via UI and recognize the card using the last 4 digit of account/card number, then use password to unlock, read the transactions. 

Deduplication: 
Recognize self transfers and ignore them: 
- logic 
- same time transfer with same amount (delta time 5 min)
- same UTR number 
- recognize internal account numbers based on data set on user.conf file where user will share their banking account number, card number and their full name, dob and other details to help tool to work perfectly. 


Spend analysis:
research on this and build a intractive dashboard to analyze this data and show user their spend habbits, and use LLM (support gemini, ollama, claude, codex) to give summary, and allow user to chat with bot and get more insigts. 