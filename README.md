<p align="center">
  <a href="https://aymanmazroui.dev">
    <picture>
      <source media="(max-width: 1079px)" srcset="./card-mobile.svg">
      <img src="./card.svg" alt="Ayman Mazroui, full-stack developer and cybersecurity student at EPITECH Strasbourg. I build solid applications, then I try to break them. Open to apprenticeships and internships. His portrait is drawn with the bytes of a hidden message.">
    </picture>
  </a>
</p>

<p align="center">
  <a href="https://aymanmazroui.dev"><img src="./links/portfolio.svg" height="36" alt="aymanmazroui.dev"></a>
  <a href="https://skillfang.com"><img src="./links/skillfang.svg" height="36" alt="skillfang.com"></a>
  <a href="https://www.linkedin.com/in/ayman-mazroui-1b13ab2b6/"><img src="./links/linkedin.svg" height="36" alt="LinkedIn"></a>
  <a href="https://tryhackme.com/p/aymanepitech"><img src="./links/tryhackme.svg" height="36" alt="TryHackMe"></a>
  <a href="mailto:aymanmazroui@proton.me"><img src="./links/email.svg" height="36" alt="Email"></a>
</p>

The portrait is a real hex dump. Decode it:

```sh
curl -sL https://github.com/yakohhhh/yakohhhh/raw/HEAD/card.svg | grep -oE '[0-9A-F]{76}' | xxd -r -p
```
