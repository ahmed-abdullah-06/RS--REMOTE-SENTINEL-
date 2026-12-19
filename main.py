# ============================================================
#  R.S. - Red Shirt AI Assistant
#  main.py — Entry point, startup sequence
# ============================================================
import brain
import config
import datetime
import voice
import memory
import skills
import random

def get_greeting():
    """Returns greeting based on time of day"""
    hour = datetime.datetime.now().hour

    if hour < 12:
        return "Good Morning"
    elif hour < 17:
        return "Good Afternoon"
    else:
        return "Good Evening"


def boot_sequence():
    """RS startup screen"""

    # Calculate current version based on experience
    current_version = memory.calculate_version()
    config.VERSION  = current_version
    mem_count       = memory.get_memory_count()

    print("=" * 50)
    print(f"  {config.FULL_NAME} - AI Assistant")
    print(f"  Version  : {config.VERSION}")
    print(f"  Creator  : {config.CREATOR}")
    print(f"  Memories : {mem_count}")
    print("=" * 50)
    print(f"\n  {get_greeting()}! I am {config.ASSISTANT_NAME}.")
    print("  I am online and ready.")
    print("  Type 'help' to see all commands.")
    print(f"{'='*50}")

    # RS speaks his greeting
    voice.speak(f"{get_greeting()}! I am RS. I am online and ready. I have {mem_count} memories stored.")
    memory.log_system(f"RS v{config.VERSION} started")

def main():
    """Main loop — RS listens for your input"""
    boot_sequence()

    voice_mode = False  # Start in text mode

    while True:
        print()

        # Voice mode or text mode
        if voice_mode:
            user_input = voice.listen()
            if user_input == "timeout":
                print(f"{config.ASSISTANT_NAME}: I didn't hear anything.")
                continue
            if user_input == "unclear":
                print(f"{config.ASSISTANT_NAME}: I didn't catch that, say it again.")
                voice.speak("I didn't catch that, say it again.")
                continue
            if user_input == "error":
                print(f"{config.ASSISTANT_NAME}: Microphone error, switching to text mode.")
                voice_mode = False
                continue
        else:
            user_input = input("You: ").strip()

        # Exit command
        if user_input.lower() in ["quit", "exit", "bye"]:
            # Save final version before shutdown
            final_version = memory.calculate_version()
            memory.save_version(final_version)
            memory.log_system(f"RS v{final_version} shutdown")

            print(f"\n{'='*50}")
            print(f"  {config.ASSISTANT_NAME} Shutting Down...")
            print(f"  Version : {final_version}")
            print(f"  Memories: {memory.get_memory_count()}")
            print(f"  {memory.get_feedback_summary()}")
            print(f"{'='*50}")
            voice.speak(f"Shutting down. Goodbye! I am now at version {final_version}.")
            break

        # Clear memory command
        if user_input.lower() in ["clear", "reset", "forget"]:
            result = brain.clear_history()
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            continue

        # --- Skill Commands ---
        # Send email
        # Command format: send email to@example.com | Subject | Body
        if user_input.lower().startswith("send email "):
            try:
                # Remove "send email " prefix
                parts = user_input[11:].split("|")

                if len(parts) < 3:
                    print(f"\n{config.ASSISTANT_NAME}: Please use this format:")
                    print("send email [address] | [subject] | [body]")
                    voice.speak("Please provide email address, subject and body.")
                    continue

                to_address = parts[0].strip()
                subject    = parts[1].strip()
                body       = parts[2].strip()

                print(f"\n{config.ASSISTANT_NAME}: Sending email...")
                result = skills.send_email(to_address, subject, body)
                print(f"{config.ASSISTANT_NAME}: {result}")
                voice.speak(result)
                memory.log_system(f"Email sent to: {to_address}")

            except Exception as e:
                print(f"{config.ASSISTANT_NAME}: Email error: {str(e)}")
            continue
        # Create file
        if user_input.lower().startswith("create file "):
            filename = user_input[12:]
            result = skills.create_file(filename)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Created file: {filename}")
            continue

        # Read file
        if user_input.lower().startswith("read file "):
            filename = user_input[10:]
            result = skills.read_file(filename)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(f"Reading file {filename}")
            memory.log_system(f"Read file: {filename}")
            continue

        # Delete file
        if user_input.lower().startswith("delete file "):
            filename = user_input[12:]
            result = skills.delete_file(filename)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Deleted file: {filename}")
            continue

        # List files
        if user_input.lower().startswith("list files"):
            # Check if folder specified
            parts = user_input.split(" ", 2)
            folder = parts[2] if len(parts) > 2 else "."
            result = skills.list_files(folder)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak("Here are the files.")
            continue

        # Delete folder
        if user_input.lower().startswith("delete folder "):
            folder_name = user_input[14:]
            result = skills.delete_folder(folder_name)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Deleted folder: {folder_name}")
            continue

        # Create folder
        if user_input.lower().startswith("create folder "):
            folder_name = user_input[14:]
            result = skills.create_folder(folder_name)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Created folder: {folder_name}")
            continue

        # Open website
        if user_input.lower().startswith("open website "):
            url = user_input[13:]
            result = skills.open_website(url)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Opened website: {url}")
            continue

        # Open app
        if user_input.lower().startswith("open "):
            app = user_input[5:]
            result = skills.open_app(app)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Opened app: {app}")
            continue

        # Search Google
        if user_input.lower().startswith("search "):
            query = user_input[7:]
            result = skills.search_web(query)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"Searched: {query}")
            continue

        # Search YouTube
        if user_input.lower().startswith("youtube "):
            query = user_input[8:]
            result = skills.search_youtube(query)
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            memory.log_system(f"YouTube search: {query}")
            continue

        # Time and date
        if user_input.lower() in ["time", "what time is it"]:
            result = skills.get_time()
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            continue

        if user_input.lower() in ["date", "what is today", "what day is it"]:
            result = skills.get_date()
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            continue

        if user_input.lower() in ["system", "system info"]:
            result = skills.get_system_info()
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            continue

        # Help command
        if user_input.lower() in ["help", "commands", "what can you do"]:
            help_text = f"""
====================================================
  {config.ASSISTANT_NAME} COMMANDS
====================================================
  GENERAL
  -------
  help                    → Show this list
  quit / exit / bye       → Shutdown RS
  clear / reset           → Clear session memory

  VOICE
  -----
  voice on                → Switch to voice mode
  voice off               → Switch to text mode

  MEMORY & EVOLUTION
  ------------------
  memory                  → Show stored memories
  patterns                → Show your top topics
  feedback                → Show rating summary
  evolve                  → Show evolution stats
  what have you learned   → Show improvement notes

  AUTOMATION
  ----------
  open [app]              → Open an application
  open website [url]      → Open a website
  search [query]          → Search Google
  youtube [query]         → Search YouTube
  time                    → Get current time
  date                    → Get current date
  system info             → Get system info

  FILES
  -----
  create file [name]      → Create a new file
  read file [name]        → Read a file
  delete file [name]      → Delete a file
  list files              → List all files
  create folder [name]    → Create a folder
  delete folder [name]    → Delete a folder

  EMAIL
  -----
  send email [to] | [subject] | [body]
====================================================
"""
            print(help_text)
            voice.speak("Here are all my commands.")
            continue

        # Evolution stats
        if user_input.lower() in ["evolve", "stats", "evolution", "level"]:
            result = memory.get_evolution_stats()
            version = memory.calculate_version()
            print(f"\n{config.ASSISTANT_NAME}: Current Version: {version}")
            print(result)
            voice.speak(f"I am currently at version {version}")
            continue

        # Improvement notes
        if user_input.lower() in ["notes", "improvement notes", "what have you learned"]:
            result = memory.get_improvement_notes()
            print(f"\n{config.ASSISTANT_NAME}: My improvement notes:\n{result}")
            voice.speak("Here are my improvement notes.")
            continue

        # Pattern summary
        if user_input.lower() in ["patterns", "my patterns", "what do i ask"]:
            result = memory.get_top_patterns()
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak("Here are your most frequent topics.")
            continue

        # Feedback summary
        if user_input.lower() in ["feedback", "how am i rating you", "your ratings"]:
            result = memory.get_feedback_summary()
            print(f"\n{config.ASSISTANT_NAME}: {result}")
            voice.speak(result)
            continue

        # Memory recall command
        if user_input.lower() in ["memory", "what do you remember", "recall"]:
            count = memory.get_memory_count()
            recent = memory.get_recent_memories(3)
            print(f"\n{config.ASSISTANT_NAME}: I have {count} memories stored.\n{recent}")
            voice.speak(f"I have {count} memories stored.")
            continue

        # Voice mode toggle
        if user_input.lower() in ["voice on", "voice mode"]:
            voice_mode = True
            print(f"\n{config.ASSISTANT_NAME}: Voice mode activated! I am listening...")
            voice.speak("Voice mode activated! I am listening.")
            continue

        if user_input.lower() in ["voice off", "text mode"]:
            voice_mode = False
            print(f"\n{config.ASSISTANT_NAME}: Switched to text mode.")
            voice.speak("Switched to text mode.")
            continue

        # Empty input check
        if not user_input:
            print(f"{config.ASSISTANT_NAME}: Say something, I am listening.")
            continue

        # Log user input and save pattern
        memory.log_user(user_input)
        memory.save_pattern(user_input)

        # Send to brain and get response
        print(f"\n{config.ASSISTANT_NAME}: Thinking...\n")
        response = brain.think(user_input)
        print(f"{config.ASSISTANT_NAME}: {response}")
        voice.speak(response)

        # Log RS response
        memory.log_rs(response)

        # Save to long term memory
        memory.save_experience(user_input, response)

        # Ask for feedback randomly every 6-7 responses
        if random.randint(1, 7) == 1:
            print(f"\n  Rate this response: [g]ood / [o]k / [b]ad / [s]kip")
            rating_input = input("  Your rating: ").strip().lower()

            if rating_input in ["g", "good"]:
                memory.save_feedback(user_input, response, "good")
                print(f"{config.ASSISTANT_NAME}: Thanks! I'll keep that in mind. ✅")
            elif rating_input in ["b", "bad"]:
                memory.save_feedback(user_input, response, "bad")
                print(f"{config.ASSISTANT_NAME}: Got it, I'll do better next time. ❌")
                # RS writes his own improvement note
                note = f"Bad response to: '{user_input}' — need to improve this area."
                memory.save_improvement_note(note)
            elif rating_input in ["o", "ok"]:
                memory.save_feedback(user_input, response, "ok")
                print(f"{config.ASSISTANT_NAME}: Noted, I'll try to improve. 🔄")

if __name__ == "__main__":
    main()