# main-flow

Orchestrates Grill → Spec → Tickets → Implement pipeline with validation gates.

## Installation

```bash
pipx install git+https://github.com/<user>/main-flow
```

## Usage

```bash
main-flow --help
main-flow grill "Build a booking system for barbershops"
main-flow spec
main-flow tickets
main-flow implement --parallel 3
main-flow status
main-flow resume
main-flow clean
```

## Development

```bash
git clone ...
cd main-flow
pipx install -e .
```

## License

MIT