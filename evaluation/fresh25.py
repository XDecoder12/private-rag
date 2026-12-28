"""Run from project root with python -m evaluation.fresh25 answers|dense|hybrid OUTPUT."""
import sys

CASES = [
("Learning","How many training hours did ONGC record in FY 2021-22, excluding its group companies?", "610,216","ar21-22.pdf:35"),
("Operations","How many wells did ONGC standalone drill during FY 2021-22?", "434","ar21-22.pdf:43"),
("Investment","What amount in INR million did ONGC report spending on solar and wind energy projects in FY 2021-22?", "10,335 million","ar21-22.pdf:39"),
("Exploration","How much 2D data did ONGC acquire in FY 2021-22, in LKM?", "1,805 LKM","ar21-22.pdf:43"),
("Education","How many scholarships for meritorious SC and ST students did ONGC describe in its FY 2021-22 report?", "1,000","ar21-22.pdf:70"),
("IP","In FY 2022-23 how many patent applications did ONGC file and how many patents were granted?", "11 filed, 14 granted","ar22-23.pdf:46"),
("Environment","How many trees had OPaL planted around its complex according to the FY 2022-23 annual report?", "49,320","ar22-23.pdf:61"),
("Renewables","In which state was the proposed 5 GW solar plant for green hydrogen in ONGC's FY 2022-23 report?", "Rajasthan","ar22-23.pdf:56"),
("CSR","How many CSR projects did ONGC undertake in FY 2022-23?", "1,175","ar22-23.pdf:62"),
("Capacity","What was ONGC's installed wind power generation capacity in MW in FY 2022-23?", "153 MW","ar22-23.pdf:97"),
("Finance","How much did ONGC spend on employee training in FY 2023-24 according to the human capital inputs, in INR million?", "5,054 million","ar23-24.pdf:34"),
("Research","What was ONGC's R&D expenditure in INR million and how many patents did it file in FY 2023-24?", "6,867 million and 9 patents","ar23-24.pdf:34"),
("Output","How much electricity did ONGC generate from wind power plants in FY 2023-24, in MU?", "175.7 MU","ar23-24.pdf:35"),
("Finance","What expenditure on employees was listed as a human capital input in FY 2023-24 in INR million?", "105,257 million","ar23-24.pdf:34"),
("Learning","How many personnel received vocational training from ONGC in FY 2024-25?", "3,546","ar24-25.pdf:11"),
("IP","How many copyrights and patents did ONGC file in FY 2024-25?", "9 copyrights, 13 patents","ar24-25.pdf:58"),
("Acquisition","How many wind plants and how many MW did OGL One Limited add according to the FY 2024-25 report?", "7 plants, 288.8 MW","ar24-25.pdf:10"),
("CSR","What record CSR expenditure in crore rupees did ONGC announce in its FY 2024-25 shareholder letter?", "929 crore","ar24-25.pdf:11"),
("IP","How many patents and copyrights were granted by Intellectual Property India according to ONGC's FY 2025-26 report?", "10 patents and 4 copyrights","ar25-26.pdf:10"),
("Renewables","What capacity of ISTS-connected solar power project did ONGC award for captive use in FY 2025-26?", "300 MW","ar25-26.pdf:10"),
("CSR","In FY 2025-26 how much CSR funding in INR million did ONGC deploy across how many Aspirational Districts?", "636 million across 48 districts","ar25-26.pdf:11"),
("Comparison","Compare ONGC's total training hours for FY 2022-23 and FY 2023-24 using each year's annual report.", "723,317 and 650,402","ar22-23.pdf:42; ar23-24.pdf:35"),
("Calculation","Using the FY 2023-24 and FY 2024-25 annual reports, how many annual scholarships were offered to disadvantaged students in each year and by how many did the count increase?", "1,000 to 2,000, increase 1,000","ar23-24.pdf:88; ar24-25.pdf:122"),
("Missing year","How many exploration wells did ONGC actually drill in FY 2037-38?",None,None),
("Missing detail","What was the serial number of the opening ceremony podium microphone at India Energy Week 2026 according to ONGC's FY 2025-26 report?",None,None),
]

if __name__ == "__main__":
    from importlib import import_module
    mode = sys.argv.pop(1)
    benchmark = import_module("evaluation.benchmark_" + mode)
    benchmark.CASES = CASES
    benchmark.QUESTIONS = [q if mode == "dense" else (c,q) for c,q,*_ in CASES]
    benchmark.main()
