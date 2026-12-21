# Governance as Code

**Applying Software Engineering Principles to GRC Program Design**

What if we designed governance programs with the same discipline we use to design software systems?

Governance as Code (GaC) applies software engineering principles to governance, risk, and compliance (GRC) program design to create governance systems that are more resilient, traceable, testable, and continuously validated.

## About Governance as Code

Traditional governance programs can depend heavily on manual processes, institutional knowledge, point-in-time testing, and evidence collection.

Governance as Code explores how established software engineering practices can be applied to GRC, including:

* Version-controlled policy management
* Automated control testing
* Compliance pipeline integration
* Infrastructure as Code for governance documentation

The goal is not to replace governance professionals or automate every governance decision. It is to design governance processes that are more resilient, repeatable, traceable, and capable of continuous assurance.

## Governance as Code Operating Model

The operating model connects three areas:

**Governance Inputs → Engineering Workflow → Continuous Assurance**

It demonstrates how business objectives and governance policies can move through version-controlled engineering workflows, continuous validation, monitoring, and evidence collection to support audit-ready governance.

![Governance as Code Operating Model](GaC.png)

## Published Article

I explore the framework and its practical applications in my ISACA Industry News article:

### Governance as Code: Applying Software Engineering Principles to GRC Program Design

Read the full article on ISACA:

https://www.isaca.org/resources/news-and-trends/industry-news/2026/governance-as-code-applying-software-engineering-principles-to-grc-program-design

## Practical Applications

This repository will expand on four practical applications introduced in the article:

1. **Version-Controlled Policy Management**
2. **Automated Control Testing**
3. **Compliance Pipeline Integration**
4. **Infrastructure as Code for Governance Documentation**

## Explore the Examples

Start with [Version-Controlled Policy Management](examples/version-controlled-policy) to see how a governance policy can be managed as a traceable, reviewable artifact using commits and pull requests.

[Machine-Readable Control](examples/machine-readable-control) extends the demonstration by representing an individual governance control in a structured format, then validating it, generating verifiable evidence and classifying the assurance action. To see it work end to end on your own machine, follow the [three-week MFA demo](examples/machine-readable-control/DEMO.md). To test your own accounts and get a sealed evidence pack, use the [starter kit](examples/machine-readable-control/KIT.md).

[Governance as Code check](skills/governance-as-code-check) is a Claude skill that runs the same MFA check on your own Okta, Entra ID or Active Directory export. Claude maps the columns and explains the results; the pinned validator makes every PASS or FAIL decision.

## What's Coming

This repository will continue to develop practical Governance as Code examples, including:

* Version-controlled governance artifacts
* Policy as Code examples
* Automated control tests
* CI/CD compliance gates
* Continuous evidence collection
* Control mapping examples
* Governance templates
* Reference architectures

## License

The code and examples in this repository are free to use under the [MIT License](LICENSE). All sample data is synthetic.

## About the Author

**Neviar Rawlinson**

Founder of **GRC Explained**

I work at the intersection of governance, risk, compliance, cybersecurity, and technology, with a focus on designing governance programs that are practical, scalable, and resilient.

Learn more at **GRC Explained:**
https://grcexplained.com
