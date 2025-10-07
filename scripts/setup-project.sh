#!/bin/bash

# Vanguard Simulation Mode - Project Setup Script
# This script sets up the development environment and git workflow

set -e

echo "🚀 Setting up Vanguard Simulation Mode Project..."

# Check if we're in the right directory
if [ ! -f "SIMULATION_MODE_ANALYSIS.md" ]; then
    echo "❌ Error: Please run this script from the project root directory"
    exit 1
fi

# Create necessary directories
echo "📁 Creating project directories..."
mkdir -p docs/phases
mkdir -p scripts
mkdir -p sample_data
mkdir -p demo_scenarios
mkdir -p simulation_data
mkdir -p test_outputs

# Set up git hooks
echo "🔧 Setting up git hooks..."
mkdir -p .git/hooks

# Pre-commit hook for code quality
cat > .git/hooks/pre-commit << 'EOF'
#!/bin/bash
echo "🔍 Running pre-commit checks..."

# Check for TODO/FIXME comments in committed files
if git diff --cached --name-only | xargs grep -l "TODO\|FIXME" 2>/dev/null; then
    echo "⚠️  Warning: Found TODO/FIXME comments in staged files"
    echo "Consider addressing these before committing"
fi

# Check for large files
large_files=$(git diff --cached --name-only | xargs ls -la 2>/dev/null | awk '$5 > 10485760 {print $9 " (" $5 " bytes)"}')
if [ ! -z "$large_files" ]; then
    echo "⚠️  Warning: Large files detected:"
    echo "$large_files"
    echo "Consider using git LFS for large files"
fi

echo "✅ Pre-commit checks completed"
EOF

chmod +x .git/hooks/pre-commit

# Create branch protection script
cat > scripts/protect-branches.sh << 'EOF'
#!/bin/bash
# Script to set up branch protection rules (requires GitHub CLI)

echo "🛡️  Setting up branch protection rules..."

# Protect main branch
gh api repos/:owner/:repo/branches/main/protection \
  --method PUT \
  --field required_status_checks='{"strict":true,"contexts":["ci/tests","ci/lint"]}' \
  --field enforce_admins=true \
  --field required_pull_request_reviews='{"required_approving_review_count":2}' \
  --field restrictions='{"users":[],"teams":[]}' \
  --field allow_force_pushes=false \
  --field allow_deletions=false

# Protect develop branch
gh api repos/:owner/:repo/branches/develop/protection \
  --method PUT \
  --field required_status_checks='{"strict":true,"contexts":["ci/tests"]}' \
  --field enforce_admins=false \
  --field required_pull_request_reviews='{"required_approving_review_count":1}' \
  --field restrictions='{"users":[],"teams":[]}' \
  --field allow_force_pushes=false \
  --field allow_deletions=false

echo "✅ Branch protection rules configured"
EOF

chmod +x scripts/protect-branches.sh

# Create development workflow script
cat > scripts/dev-workflow.sh << 'EOF'
#!/bin/bash
# Development workflow helper script

case "$1" in
    "start-phase")
        if [ -z "$2" ]; then
            echo "Usage: $0 start-phase <phase-name>"
            echo "Available phases: export-enhancement, backend-infrastructure, playback-control, frontend-mode, image-serving, scenario-library, testing-polish"
            exit 1
        fi
        
        phase_name="$2"
        branch_name="feature/sim-${phase_name}"
        
        echo "🚀 Starting phase: $phase_name"
        echo "📋 Creating branch: $branch_name"
        
        git checkout develop
        git pull origin develop
        git checkout -b "$branch_name"
        
        echo "✅ Ready to work on $phase_name"
        echo "📝 Don't forget to update PHASE_${phase_name^^}_DETAILED_PLAN.md"
        ;;
        
    "complete-phase")
        if [ -z "$2" ]; then
            echo "Usage: $0 complete-phase <phase-name>"
            exit 1
        fi
        
        phase_name="$2"
        branch_name="feature/sim-${phase_name}"
        
        echo "🏁 Completing phase: $phase_name"
        
        # Check if we're on the right branch
        current_branch=$(git branch --show-current)
        if [ "$current_branch" != "$branch_name" ]; then
            echo "❌ Error: Not on branch $branch_name (currently on $current_branch)"
            exit 1
        fi
        
        # Run tests
        echo "🧪 Running tests..."
        # Add test commands here
        
        # Update changelog
        echo "📝 Updating changelog..."
        # Add changelog update here
        
        # Create pull request
        echo "🔄 Creating pull request..."
        git push origin "$branch_name"
        gh pr create --title "Complete Phase: $phase_name" --body "Phase $phase_name implementation completed" --base develop
        
        echo "✅ Phase $phase_name completed and PR created"
        ;;
        
    "sync-main")
        echo "🔄 Syncing with main branch..."
        git checkout main
        git pull origin main
        git checkout develop
        git merge main
        git push origin develop
        echo "✅ Synced with main"
        ;;
        
    "create-hotfix")
        if [ -z "$2" ]; then
            echo "Usage: $0 create-hotfix <issue-description>"
            exit 1
        fi
        
        issue_desc="$2"
        branch_name="hotfix/$(echo "$issue_desc" | tr ' ' '-')"
        
        echo "🚨 Creating hotfix: $issue_desc"
        git checkout main
        git pull origin main
        git checkout -b "$branch_name"
        echo "✅ Hotfix branch created: $branch_name"
        ;;
        
    *)
        echo "Vanguard Simulation Mode - Development Workflow Helper"
        echo ""
        echo "Usage: $0 <command> [args]"
        echo ""
        echo "Commands:"
        echo "  start-phase <phase-name>     Start a new development phase"
        echo "  complete-phase <phase-name>  Complete current phase and create PR"
        echo "  sync-main                    Sync develop branch with main"
        echo "  create-hotfix <description>  Create hotfix branch for critical issues"
        echo ""
        echo "Available phases:"
        echo "  export-enhancement"
        echo "  backend-infrastructure"
        echo "  playback-control"
        echo "  frontend-mode"
        echo "  image-serving"
        echo "  scenario-library"
        echo "  testing-polish"
        ;;
esac
EOF

chmod +x scripts/dev-workflow.sh

# Create phase tracking script
cat > scripts/track-progress.sh << 'EOF'
#!/bin/bash
# Progress tracking script

echo "📊 Vanguard Simulation Mode - Progress Tracking"
echo "=============================================="

# Count completed tasks
total_tasks=$(find . -name "*.md" -exec grep -l "\[x\]" {} \; | wc -l)
completed_tasks=$(find . -name "*.md" -exec grep -c "\[x\]" {} \; | awk '{sum+=$1} END {print sum}')

echo "📋 Tasks: $completed_tasks completed"
echo ""

# Show current phase
current_branch=$(git branch --show-current)
if [[ $current_branch == feature/sim-* ]]; then
    phase_name=$(echo $current_branch | sed 's/feature\/sim-//')
    echo "🎯 Current Phase: $phase_name"
else
    echo "🎯 Current Branch: $current_branch"
fi

echo ""

# Show recent commits
echo "📝 Recent Commits:"
git log --oneline -5

echo ""

# Show branch status
echo "🌿 Branch Status:"
git status --porcelain

echo ""

# Show next steps
echo "🎯 Next Steps:"
if [ -f "PHASE_1_DETAILED_PLAN.md" ]; then
    echo "1. Review Phase 1 detailed plan"
    echo "2. Set up development environment"
    echo "3. Begin implementation"
else
    echo "1. Complete project setup"
    echo "2. Create detailed phase plans"
    echo "3. Assign team members"
fi
EOF

chmod +x scripts/track-progress.sh

# Create CI/CD configuration template
cat > .github/workflows/simulation-mode-ci.yml << 'EOF'
name: Simulation Mode CI/CD

on:
  push:
    branches: [ main, develop, feature/sim-* ]
  pull_request:
    branches: [ main, develop ]

jobs:
  test-backend:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: [3.11, 3.12]
    
    steps:
    - uses: actions/checkout@v4
    
    - name: Set up Python ${{ matrix.python-version }}
      uses: actions/setup-python@v4
      with:
        python-version: ${{ matrix.python-version }}
    
    - name: Install dependencies
      run: |
        cd james_rpi
        pip install -e .
        pip install pytest pytest-asyncio
    
    - name: Run tests
      run: |
        cd james_rpi
        pytest tests/ -v --cov=src/nah
    
    - name: Run linting
      run: |
        cd james_rpi
        hatch run lint:all

  test-frontend:
    runs-on: ubuntu-latest
    
    steps:
    - uses: actions/checkout@v4
    
    - name: Set up Flutter
      uses: subosito/flutter-action@v2
      with:
        flutter-version: '3.16.0'
    
    - name: Install dependencies
      run: |
        cd vanguard/FlutterApp
        flutter pub get
    
    - name: Run tests
      run: |
        cd vanguard/FlutterApp
        flutter test
    
    - name: Analyze code
      run: |
        cd vanguard/FlutterApp
        flutter analyze

  build-and-deploy:
    needs: [test-backend, test-frontend]
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main'
    
    steps:
    - uses: actions/checkout@v4
    
    - name: Build Python package
      run: |
        cd james_rpi
        hatch build
    
    - name: Build Flutter app
      run: |
        cd vanguard/FlutterApp
        flutter build apk --release
    
    - name: Upload artifacts
      uses: actions/upload-artifact@v3
      with:
        name: simulation-mode-builds
        path: |
          james_rpi/dist/
          vanguard/FlutterApp/build/app/outputs/flutter-apk/
EOF

# Create README for scripts
cat > scripts/README.md << 'EOF'
# Vanguard Simulation Mode - Scripts

This directory contains utility scripts for managing the simulation mode project.

## Available Scripts

### `setup-project.sh`
Initial project setup script that:
- Creates necessary directories
- Sets up git hooks
- Creates development workflow scripts
- Sets up CI/CD configuration

### `dev-workflow.sh`
Development workflow helper that provides commands for:
- `start-phase <phase-name>`: Start a new development phase
- `complete-phase <phase-name>`: Complete current phase and create PR
- `sync-main`: Sync develop branch with main
- `create-hotfix <description>`: Create hotfix branch for critical issues

### `track-progress.sh`
Progress tracking script that shows:
- Current task completion status
- Recent commits
- Branch status
- Next steps

### `protect-branches.sh`
Sets up branch protection rules for main and develop branches (requires GitHub CLI).

## Usage

Make scripts executable and run them from the project root:

```bash
chmod +x scripts/*.sh
./scripts/setup-project.sh
./scripts/dev-workflow.sh start-phase export-enhancement
./scripts/track-progress.sh
```

## Requirements

- Git
- GitHub CLI (for branch protection)
- Python 3.11+
- Flutter 3.16.0+
- Hatch (for Python package management)
EOF

echo "✅ Project setup completed!"
echo ""
echo "📋 Next steps:"
echo "1. Review the project plan: PROJECT_PLAN.md"
echo "2. Check the changelog: CHANGELOG.md"
echo "3. Start Phase 1: ./scripts/dev-workflow.sh start-phase export-enhancement"
echo "4. Track progress: ./scripts/track-progress.sh"
echo ""
echo "🎯 Ready to begin simulation mode implementation!"
