with open("out.txt") as f:
    text = f.read()

with open("final.txt", "w") as f:
    f.write(text.upper())
